"""The playbook written into a project's CLAUDE.md covers every state `share` can report."""

from __future__ import annotations

from pathlib import Path

import pytest

from haywire_studio.playbook import (
    render_playbook,
)

pytestmark = pytest.mark.unit


def test_generated_claude_md_carries_the_playbook(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from haywire_studio.init import init_project

    monkeypatch.chdir(tmp_path)
    init_project("my-project", auto_sync=False)

    claude = (tmp_path / "my-project" / "CLAUDE.md").read_text()
    assert render_playbook() in claude
