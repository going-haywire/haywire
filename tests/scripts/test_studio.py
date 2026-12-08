"""dev/scripts/studio.py: which command starts, stops or reports a folder's studio."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from scripts import studio
from scripts.studio import FULL, command, gone_environment, scope_unit

UMBRELLA = "/home/me/.local/bin/haywire-studio"


def test_start_runs_the_full_studio_when_the_umbrella_s_command_is_on_the_path():
    argv, note = command("start", ["--browser"], UMBRELLA)
    assert argv == [UMBRELLA, "studio", "start", "--browser"]
    assert note == FULL


def test_stop_and_status_use_the_checkout_s_own_environment_either_way():
    for action in ("stop", "status"):
        for umbrella in (UMBRELLA, None):
            own = ["uv", "run", "--frozen", "haywire", "studio", action]
            assert command(action, [], umbrella) == (own, None)


def _sidecar(root, **ident):
    (root / ".haywire").mkdir()
    (root / ".haywire" / "studio.json").write_text(json.dumps({"pid": 1, **ident}), encoding="utf-8")


def test_a_studio_whose_interpreter_exists_passes(tmp_path):
    python = tmp_path / "env" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.touch()
    _sidecar(tmp_path, executable=str(python))
    assert gone_environment(tmp_path) is None


def test_a_studio_whose_environment_was_deleted_names_the_folder(tmp_path):
    _sidecar(tmp_path, executable=str(tmp_path / "builds" / ".tmpX" / "bin" / "python"))
    assert gone_environment(tmp_path) == tmp_path / "builds" / ".tmpX"


def test_a_sidecar_without_an_interpreter_or_no_sidecar_passes(tmp_path):
    assert gone_environment(tmp_path) is None
    _sidecar(tmp_path)
    assert gone_environment(tmp_path) is None


def test_two_folders_of_the_same_name_get_two_scopes(tmp_path):
    assert scope_unit(tmp_path / "core" / "feat-audio") != scope_unit(tmp_path / "lib" / "feat-audio")


def test_the_studio_s_cgroups_come_from_its_record_and_the_pid_start_wrote(tmp_path):
    own = Path(f"/proc/{os.getpid()}/cgroup")
    if not own.exists():
        pytest.skip("no /proc")
    expected = [line[3:] for line in own.read_text().splitlines() if line.startswith("0::")]
    _sidecar(tmp_path)
    (tmp_path / ".haywire" / "studio.json").write_text(json.dumps({"pid": os.getpid()}))
    assert studio.studio_cgroups(tmp_path) == expected
    (tmp_path / ".haywire" / "studio.json").write_text("{}")
    (tmp_path / ".haywire" / "studio.pid").write_text(str(os.getpid()))
    assert studio.studio_cgroups(tmp_path) == expected
    (tmp_path / ".haywire" / "studio.pid").write_text("garbage")
    assert studio.studio_cgroups(tmp_path) == []


class Fake:
    """``main`` with git, the studio command and systemd faked; records what ran."""

    def __init__(self, monkeypatch, root, *, state, can=True, in_scope=False, code=0):
        self.root, self.state, self.in_scope, self.code = root, state, in_scope, code
        self.ran: list[list[str]] = []
        self.stopped: list[str] = []
        monkeypatch.setattr(studio.subprocess, "run", self.run)
        monkeypatch.setattr(studio.shutil, "which", lambda name: None)
        monkeypatch.setattr(studio, "scope_state", lambda unit: self.state)
        monkeypatch.setattr(studio, "can_scope", lambda: can)
        monkeypatch.setattr(studio, "studio_in_scope", lambda root, unit: self.in_scope)
        monkeypatch.setattr(studio, "stop_scope", self.stop)

    def run(self, argv, **kwargs):
        if argv[0] == "git":
            return subprocess.CompletedProcess(argv, 0, stdout=f"{self.root}\n")
        self.ran.append(argv)
        return subprocess.CompletedProcess(argv, self.code)

    def stop(self, unit):
        self.stopped.append(unit)
        self.state = "inactive"


# macOS: the launchd job. launchctl is faked; nothing here needs a real launchd.

LABEL = "haywire-studio-x-1234abcd"
DOMAIN = "gui/501"


PRINT_RUNNING = "gui/501/x = {\n\tactive count = 1\n\tstate = running\n\tlast exit code = (never exited)\n"
PRINT_DONE = (
    "gui/501/x = {\n\tstate = not running\n\tlast exit code = 3\n\tendpoints = {\n\t\tstate = active\n"
)


@pytest.mark.parametrize(
    ("code", "out", "expected"),
    [(0, PRINT_RUNNING, ("running", None)), (0, PRINT_DONE, ("not running", 3)), (113, "", None)],
)
def test_the_job_state_comes_from_launchctl_print(monkeypatch, code, out, expected):
    done = subprocess.CompletedProcess([], code, stdout=out, stderr="")
    monkeypatch.setattr(studio.subprocess, "run", lambda *a, **k: done)
    assert studio.job_state(DOMAIN, LABEL) == expected


def _studio_json(root, pid):
    (root / ".haywire").mkdir(exist_ok=True)
    (root / ".haywire" / "studio.json").write_text(json.dumps({"pid": pid}), encoding="utf-8")


class Launchd:
    """``main`` on macOS with git, the studio command and launchctl faked; records what ran.

    ``bootstrap`` 0 starts the job: it "runs" the start, which writes ``studio.json`` with this
    process's pid (a live one) and output to the job's log, and ends with ``exit``.
    """

    def __init__(self, monkeypatch, root, *, bootstrap=0, exit=0, studio_up=False, code=0):
        self.root, self.bootstrap, self.exit, self.code = root, bootstrap, exit, code
        self.ran: list[list[str]] = []
        self.loaded = False
        self.polls = 0
        monkeypatch.setattr(studio.subprocess, "run", self.run)
        monkeypatch.setattr(studio.shutil, "which", lambda name, **kw: None)
        monkeypatch.setattr(studio, "launchd_domain", lambda: DOMAIN)
        monkeypatch.setattr(studio.time, "sleep", lambda s: None)
        (root / ".haywire").mkdir(exist_ok=True)
        if studio_up:
            _studio_json(root, os.getpid())

    def run(self, argv, **kwargs):
        if argv[0] == "git":
            return subprocess.CompletedProcess(argv, 0, stdout=f"{self.root}\n")
        self.ran.append(list(argv))
        if argv[:2] == ["launchctl", "bootstrap"]:
            self.loaded = self.bootstrap == 0
            return subprocess.CompletedProcess(argv, self.bootstrap)
        if argv[:2] == ["launchctl", "bootout"]:
            self.loaded = False
            return subprocess.CompletedProcess(argv, 0)
        if argv[:2] == ["launchctl", "print"]:
            if not self.loaded:
                return subprocess.CompletedProcess(argv, 113, stdout="")
            self.polls += 1
            if self.polls == 1:
                return subprocess.CompletedProcess(argv, 0, stdout=PRINT_RUNNING)
            _studio_json(self.root, os.getpid())
            (self.root / studio.JOB_LOG).write_text("The studio is up\n")
            done = PRINT_DONE.replace("= 3", f"= {self.exit}")
            return subprocess.CompletedProcess(argv, 0, stdout=done)
        return subprocess.CompletedProcess(argv, self.code)

    def launchctl(self, verb):
        return [argv for argv in self.ran if argv[:2] == ["launchctl", verb]]


def test_stop_boots_the_job_out(monkeypatch, tmp_path):
    fake = Launchd(monkeypatch, tmp_path)
    fake.loaded = True
    (tmp_path / studio.JOB_RECORD).write_text("{}")
    assert studio.main(["stop"]) == 0
    assert fake.launchctl("bootout") == [["launchctl", "bootout", f"{DOMAIN}/{studio.job_label(tmp_path)}"]]
    assert not (tmp_path / studio.JOB_RECORD).exists()
