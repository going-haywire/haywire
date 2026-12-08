"""Exit codes, dry-run safety, and that a run never prompts."""

from __future__ import annotations

import json

import pytest

from tests.rename.test_planner import _workspace


@pytest.mark.unit
def test_dry_run_changes_nothing_and_exits_zero(tmp_path, capsys):
    from haywire_studio.packaging.rename import run_rename_cli

    ws = _workspace(tmp_path)
    code = run_rename_cli(old_library="hay-src", new_name="hay-dst", workspace_root=ws, dry_run=True)

    assert code == 0
    assert (ws / "barn" / "hay-src").is_dir()
    data = json.loads((ws / "flows" / "g.haywire").read_text())
    assert data["nodes"]["n"]["registry_key"] == "hay-src:node:Add"
    assert "without --dry-run" in capsys.readouterr().out


@pytest.mark.unit
def test_dry_run_of_invalid_rename_exits_nonzero(tmp_path):
    """The old code exited 0 on a bogus dry run; validation now runs first."""
    from haywire_studio.packaging.rename import run_rename_cli

    ws = _workspace(tmp_path)
    code = run_rename_cli(old_library="hay-nonexistent", new_name="hay-dst", workspace_root=ws, dry_run=True)
    assert code != 0
