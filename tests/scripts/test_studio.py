"""dev/scripts/studio.py: which command starts, stops or reports a folder's studio."""

from __future__ import annotations

import json

from scripts.studio import FULL, OWN, command, gone_environment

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
