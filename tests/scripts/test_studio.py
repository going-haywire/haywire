"""dev/scripts/studio.py: which command starts, stops or reports a folder's studio."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from scripts import studio
from scripts.studio import FULL, OWN, command, gone_environment, in_scope, scope_state, scope_unit

UMBRELLA = "/home/me/.local/bin/haywire-studio"


def test_start_runs_the_full_studio_when_the_umbrella_s_command_is_on_the_path():
    argv, note = command("start", ["--browser"], UMBRELLA)
    assert argv == [UMBRELLA, "studio", "start", "--browser"]
    assert note == FULL


def test_start_falls_back_to_the_checkout_s_own_environment_and_says_so():
    argv, note = command("start", ["--browser"], None)
    assert argv == ["uv", "run", "--frozen", "haywire", "studio", "start", "--browser"]
    assert note == OWN
    assert "libraries from other repositories are missing" in OWN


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


def test_the_scope_is_named_after_the_folder_and_its_path(tmp_path):
    unit = scope_unit(tmp_path / "fix-own-scope")
    assert unit.startswith("haywire-studio-fix-own-scope-")
    assert unit.endswith(".scope")
    assert unit == scope_unit(tmp_path / "fix-own-scope")
    assert scope_unit(tmp_path / "my folder@2").startswith("haywire-studio-my-folder-2-")


def test_two_folders_of_the_same_name_get_two_scopes(tmp_path):
    assert scope_unit(tmp_path / "core" / "feat-audio") != scope_unit(tmp_path / "lib" / "feat-audio")


def test_start_runs_in_a_transient_scope_that_goes_with_its_last_process():
    argv = [UMBRELLA, "studio", "start"]
    assert in_scope(argv, "haywire-studio-x.scope") == [
        "systemd-run",
        "--user",
        "--scope",
        "--collect",
        "--quiet",
        "--unit=haywire-studio-x.scope",
        "--",
        *argv,
    ]


def test_without_systemd_there_is_no_scope_and_start_runs_as_before(monkeypatch):
    monkeypatch.setattr(studio.shutil, "which", lambda name: None)
    assert scope_state("haywire-studio-x.scope") is None
    monkeypatch.setattr(studio.sys, "platform", "darwin")
    monkeypatch.setattr(studio.shutil, "which", lambda name: f"/usr/bin/{name}")
    assert scope_state("haywire-studio-x.scope") is None


def test_a_user_manager_that_does_not_answer_means_no_scope(monkeypatch):
    monkeypatch.setattr(studio.sys, "platform", "linux")
    monkeypatch.setattr(studio.shutil, "which", lambda name: f"/usr/bin/{name}")
    failed = subprocess.CompletedProcess([], 1, stdout="", stderr="Failed to connect to bus")
    monkeypatch.setattr(studio.subprocess, "run", lambda *a, **k: failed)
    assert scope_state("haywire-studio-x.scope") is None
    answered = subprocess.CompletedProcess([], 0, stdout="inactive\n", stderr="")
    monkeypatch.setattr(studio.subprocess, "run", lambda *a, **k: answered)
    assert scope_state("haywire-studio-x.scope") == "inactive"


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


def test_main_starts_the_studio_in_its_scope_and_confirms_it(monkeypatch, tmp_path, capsys):
    fake = Fake(monkeypatch, tmp_path, state="inactive", in_scope=True)
    assert studio.main(["start"]) == 0
    unit = scope_unit(tmp_path)
    assert fake.ran == [in_scope(command("start", [], None)[0], unit)]
    assert f"runs in a scope of its own, {unit}" in capsys.readouterr().out


def test_main_says_so_when_the_running_studio_is_outside_its_scope(monkeypatch, tmp_path, capsys):
    Fake(monkeypatch, tmp_path, state="inactive", in_scope=False)
    assert studio.main(["start"]) == 0
    out = capsys.readouterr().out
    assert "runs outside its scope" in out
    assert "runs in a scope of its own" not in out


def test_main_starts_the_studio_as_before_without_systemd(monkeypatch, tmp_path, capsys):
    fake = Fake(monkeypatch, tmp_path, state=None)
    assert studio.main(["start"]) == 0
    assert fake.ran == [command("start", [], None)[0]]
    assert "scope" not in capsys.readouterr().out


def test_main_falls_back_and_says_so_when_systemd_cannot_start_a_scope(monkeypatch, tmp_path, capsys):
    fake = Fake(monkeypatch, tmp_path, state="inactive", can=False)
    assert studio.main(["start"]) == 0
    assert fake.ran == [command("start", [], None)[0]]
    out = capsys.readouterr().out
    assert "systemd cannot start a scope here" in out
    assert "runs outside its scope" not in out


def test_main_clears_a_scope_a_dead_studio_left_and_starts_in_it(monkeypatch, tmp_path):
    fake = Fake(monkeypatch, tmp_path, state="active", in_scope=False)
    studio.main(["start"])
    unit = scope_unit(tmp_path)
    assert fake.stopped == [unit]
    assert fake.ran == [in_scope(command("start", [], None)[0], unit)]


def test_main_leaves_a_scope_holding_the_running_studio_alone(monkeypatch, tmp_path):
    fake = Fake(monkeypatch, tmp_path, state="active", in_scope=True)
    assert studio.main(["start"]) == 0
    assert fake.stopped == []
    assert fake.ran == [command("start", [], None)[0]]


def test_stop_also_stops_what_is_left_in_the_scope(monkeypatch, tmp_path):
    fake = Fake(monkeypatch, tmp_path, state="active")
    assert studio.main(["stop"]) == 0
    assert fake.ran == [command("stop", [], None)[0]]
    assert fake.stopped == [scope_unit(tmp_path)]


def test_stop_leaves_the_scope_of_a_studio_it_did_not_stop(monkeypatch, tmp_path):
    fake = Fake(monkeypatch, tmp_path, state="active", code=1)
    assert studio.main(["stop"]) == 1
    assert fake.stopped == []


def test_status_names_the_scope_the_studio_runs_in(monkeypatch, tmp_path, capsys):
    Fake(monkeypatch, tmp_path, state="active", in_scope=True)
    assert studio.main(["status"]) == 0
    assert f"Scope:  {scope_unit(tmp_path)}; the studio outlives" in capsys.readouterr().out


def test_status_names_the_cgroup_of_a_studio_outside_its_scope(monkeypatch, tmp_path, capsys):
    Fake(monkeypatch, tmp_path, state="inactive", in_scope=False)
    cgroup = "/user.slice/app.slice/t3code-claude-1.scope"
    monkeypatch.setattr(studio, "studio_cgroups", lambda root: [cgroup])
    studio.main(["status"])
    assert "Scope:  none; the studio runs in t3code-claude-1.scope" in capsys.readouterr().out
