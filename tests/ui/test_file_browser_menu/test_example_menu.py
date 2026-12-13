"""An example graph's file menu offers what to do with the graph, not its raw file in an editor (#506)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from tests.ui.test_file_browser_menu.test_session_file_menu_provider import (
    _make_provider_under_test,
    _patched_popup,
    _visible_panel,
)


def _menu_entries(tmp_path: Path, *, example: bool) -> set[str]:
    """The labels of the FileMenu panels that poll true for a .haywire file (not a code-editor extension)."""
    from haybale_haystack.panels.file_browser.menu.file import OpenInHaystackMenuPanel
    from haybale_studio.panels.file_browser.menu.file import (
        OpenInCodeEditorMenuPanel,
        OpenInFileViewerMenuPanel,
    )
    from haybale_studio.states.file_browser_state import FileBrowserState
    from tests.conftest import attach_stub_session

    graph = tmp_path / "demo.haywire"
    graph.write_text("{}")
    state = attach_stub_session(FileBrowserState())
    state.right_clicked_file = graph
    state.right_clicked_example = example
    ctx = MagicMock()
    ctx.data = {FileBrowserState: state}
    panels = (OpenInHaystackMenuPanel, OpenInCodeEditorMenuPanel, OpenInFileViewerMenuPanel)
    return {panel.class_identity.label for panel in panels if panel.poll(ctx)}


@pytest.mark.parametrize(
    ("example", "entries"),
    [
        (True, {"Load into Haystack"}),
        (False, {"Load into Haystack", "Open in File Viewer"}),
    ],
)
def test_an_example_menu_leaves_out_the_editors(tmp_path: Path, example: bool, entries: set[str]) -> None:
    """The raw JSON of an example means nothing to a user; a file in the File Browser keeps them."""
    assert _menu_entries(tmp_path, example=example) == entries


def test_a_menu_closed_for_an_example_leaves_the_next_one_a_plain_file() -> None:
    provider, ctx, session, panel_registry, state = _make_provider_under_test(panels=[_visible_panel()])
    captured: dict[str, Callable[[], None]] = {}
    popup = _patched_popup()
    popup.on_close = lambda callback: captured.setdefault("close", callback)

    with patch.object(provider, "_build_popup", return_value=popup):
        provider.on_file_context(pos=(0, 0), path=Path("/tmp/demo.haywire"), example=True)
    assert state.right_clicked_example is True
    captured["close"]()

    assert state.right_clicked_example is False
