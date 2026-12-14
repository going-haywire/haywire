"""The graph-file menu: a graph's actions, in the file browser's menu and on its own (#506).

The file browser's menu shows them on top of the file's own entries; a list of graphs
elsewhere (Component Detail's and the Library Detail's examples) opens them alone, without
the file's editors. Rendered through the real provider, registry and panels, since which
rows a menu holds is decided by the whole tree: the surface gates, the hosting panel, the
panels' polls.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from nicegui import ui
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from haywire.core.library.identity import LibraryIdentity
from haywire.ui.panel.base import BasePanel
from tests.conftest import attach_stub_session

_LIBRARY = LibraryIdentity(
    label="fake", version="0.1", folder_path="/tmp/fake", module_name="fake", name="fake"
)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def user() -> AsyncGenerator[User, None]:
    async with user_simulation() as u:
        yield u


def _context(file: Path | None):  # untyped: a SessionContext stand-in
    from haybale_studio.states.file_browser_state import FileBrowserState

    state = attach_stub_session(FileBrowserState())
    state.right_clicked_file = file
    return SimpleNamespace(
        data={FileBrowserState: state}, app=MagicMock(), session_id="t", can_access=lambda required: True
    )


@pytest.mark.parametrize(("name", "applies"), [("demo.haywire", True), ("notes.txt", False), (None, False)])
def test_the_graph_file_menu_applies_to_a_graph_only(name: str | None, applies: bool) -> None:
    from haybale_studio.surfaces import GraphFileMenu

    assert GraphFileMenu.poll(_context(Path("/tmp") / name if name else None)) is applies


def _labels(panels: list[type[BasePanel]]) -> list[str]:
    """The rows *panels* draw: each draws its label (wording is the panels', not this test's)."""
    return [panel.class_identity.label for panel in panels]


async def _menu_rows(user: User, tmp_path: Path, *, graph_menu: bool) -> list[str]:
    """The rows of the menu the provider opens on a graph file, top to bottom."""
    from haybale_haystack.panels.file_browser.menu.file import OpenInHaystackMenuPanel
    from haybale_studio.editors.file_browser_menu.provider import SessionFileMenuProvider
    from haybale_studio.panels.file_browser.menu.file import (
        GraphFileSectionPanel,
        OpenInCodeEditorMenuPanel,
        OpenInFileViewerMenuPanel,
    )
    from haywire.ui.panel import PanelRegistry

    registry = PanelRegistry()
    for panel in (
        GraphFileSectionPanel,
        OpenInHaystackMenuPanel,
        OpenInCodeEditorMenuPanel,
        OpenInFileViewerMenuPanel,
    ):
        registry._register_class(panel, _LIBRARY)
    graph = tmp_path / "demo.haywire"
    graph.write_text("{}")
    popups: list[ui.element] = []

    @ui.page("/")
    def page() -> None:
        provider = SessionFileMenuProvider(
            context=_context(None), session=MagicMock(), panel_registry=registry
        )
        build = provider._build_popup

        def _kept(pos: tuple[float, float]) -> ui.element:
            popups.append(build(pos))
            return popups[-1]

        with patch.object(provider, "_build_popup", side_effect=_kept):
            open_menu = provider.on_graph_context if graph_menu else provider.on_file_context
            open_menu(pos=(0, 0), path=graph)

    await user.open("/")
    return [element.text for element in popups[0].descendants() if isinstance(element, ui.label)]


@pytest.mark.anyio
async def test_a_graph_in_the_file_browser_offers_its_actions_above_the_files(
    user: User, tmp_path: Path
) -> None:
    from haybale_haystack.panels.file_browser.menu.file import OpenInHaystackMenuPanel
    from haybale_studio.panels.file_browser.menu.file import OpenInFileViewerMenuPanel

    rows = await _menu_rows(user, tmp_path, graph_menu=False)

    assert rows == _labels([OpenInHaystackMenuPanel, OpenInFileViewerMenuPanel])


@pytest.mark.anyio
async def test_a_graph_listed_elsewhere_offers_its_actions_only(user: User, tmp_path: Path) -> None:
    """An example's raw file means nothing to a user: no file viewer, no editor."""
    from haybale_haystack.panels.file_browser.menu.file import OpenInHaystackMenuPanel

    rows = await _menu_rows(user, tmp_path, graph_menu=True)

    assert rows == _labels([OpenInHaystackMenuPanel])
