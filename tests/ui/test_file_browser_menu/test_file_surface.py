"""FileMenu — the surface the file-browser right-click menu opens."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock


def test_file_menu_applies_when_right_clicked():
    from haybale_studio.states.file_browser_state import FileBrowserState
    from haybale_studio.surfaces import FileMenu
    from tests.conftest import attach_stub_session

    ctx = MagicMock()
    state_inst = attach_stub_session(FileBrowserState())
    state_inst.right_clicked_file = Path("/tmp/x.haywire")
    ctx.data = {FileBrowserState: state_inst}
    assert FileMenu.poll(ctx) is True
