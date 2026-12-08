"""OpenInHaystackPanel — file-context-menu entry for .haywire files."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

from tests.conftest import attach_stub_session


def test_panel_polls_true_for_haywire_file():
    from haybale_haystack.panels.file_browser.menu.file import OpenInHaystackMenuPanel as OpenInHaystackPanel
    from haybale_studio.states.file_browser_state import FileBrowserState

    ctx = MagicMock()
    state = attach_stub_session(FileBrowserState())
    state.right_clicked_file = Path("/tmp/foo.haywire")
    ctx.data = {FileBrowserState: state}

    assert OpenInHaystackPanel.poll(ctx) is True


def test_panel_polls_false_for_non_haywire_file():
    from haybale_haystack.panels.file_browser.menu.file import OpenInHaystackMenuPanel as OpenInHaystackPanel
    from haybale_studio.states.file_browser_state import FileBrowserState

    ctx = MagicMock()
    state = attach_stub_session(FileBrowserState())
    state.right_clicked_file = Path("/tmp/foo.txt")
    ctx.data = {FileBrowserState: state}

    assert OpenInHaystackPanel.poll(ctx) is False
