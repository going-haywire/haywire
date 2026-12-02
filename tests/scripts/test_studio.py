"""dev/scripts/studio.py: which command starts, stops or reports a folder's studio."""

from __future__ import annotations

import json
import subprocess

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


def test_the_scope_is_named_after_the_folder_in_characters_a_unit_name_can_hold(tmp_path):
    assert scope_unit(tmp_path / "fix-own-scope") == "haywire-studio-fix-own-scope.scope"
    assert scope_unit(tmp_path / "my folder@2") == "haywire-studio-my-folder-2.scope"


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


def _main_with(monkeypatch, tmp_path, state):
    """Run main('start') with git, systemd and the studio faked; return the argv it ran."""
    ran = []

    def run(argv, **kwargs):
        if argv[0] == "git":
            return subprocess.CompletedProcess(argv, 0, stdout=f"{tmp_path}\n")
        ran.append(argv)
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr(studio.subprocess, "run", run)
    monkeypatch.setattr(studio.shutil, "which", lambda name: None)
    monkeypatch.setattr(studio, "scope_state", lambda unit: state)
    assert studio.main(["start"]) == 0
    return ran


def test_main_starts_the_studio_in_its_scope_where_systemd_is(monkeypatch, tmp_path):
    ran = _main_with(monkeypatch, tmp_path, "inactive")
    assert ran == [in_scope(command("start", [], None)[0], scope_unit(tmp_path))]


def test_main_starts_the_studio_as_before_without_systemd(monkeypatch, tmp_path):
    ran = _main_with(monkeypatch, tmp_path, None)
    assert ran == [command("start", [], None)[0]]
