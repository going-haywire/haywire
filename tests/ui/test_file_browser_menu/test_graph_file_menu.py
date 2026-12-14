"""The graph-file menu: a graph's actions, in the file browser's menu and on its own (#506).

The file browser's menu shows them on top of the file's own entries; a list of graphs
elsewhere (Component Detail's and the Library Detail's examples) opens them alone, without
the file's entries. Rendered through the real provider and the panels the barn's libraries
register, since which rows a menu holds is decided by the whole tree: the surface gates,
the hosting panel, the panels' polls.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
from nicegui import ui
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from haywire.ui.panel.base import BasePanel
from haywire.ui.panel.registry import PanelRegistry
from tests.conftest import attach_stub_session


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def user() -> AsyncGenerator[User, None]:
    async with user_simulation() as u:
        yield u


def _context(file: Path | None):  # untyped: a SessionContext stand-in
    """A session's context as the menus read it: the file the menu is open on, full access."""
    from haybale_studio.states.file_browser_state import FileBrowserState

    state = attach_stub_session(FileBrowserState())
    state.right_clicked_file = file
    return SimpleNamespace(data={FileBrowserState: state}, can_access=lambda required: True)


@pytest.mark.parametrize(("name", "applies"), [("demo.haywire", True), ("notes.txt", False), (None, False)])
def test_the_graph_file_menu_applies_to_a_graph_only(name: str | None, applies: bool) -> None:
    from haybale_studio.surfaces import GraphFileMenu

    assert GraphFileMenu.poll(_context(Path("/tmp") / name if name else None)) is applies


def _label(panel: type[BasePanel]) -> str:
    """The row *panel* draws: its label (wording is the panel's, not this test's)."""
    return panel.class_identity.label


async def _menu_rows(user: User, registry: PanelRegistry, graph: Path, *, graph_menu: bool) -> list[str]:
    """The rows of the menu the provider opens on *graph*, top to bottom."""
    from haybale_studio.editors.file_browser_menu.provider import SessionFileMenuProvider

    @ui.page("/")
    def page() -> None:
        # The session is reached only by a row's click, which these tests don't make.
        provider = SessionFileMenuProvider(
            context=_context(None), session=cast(Any, SimpleNamespace()), panel_registry=registry
        )
        open_menu = provider.on_graph_context if graph_menu else provider.on_file_context
        open_menu(pos=(0, 0), path=graph)

    await user.open("/")
    assert user.client is not None  # the page is open
    return [element.text for element in user.client.layout.descendants() if isinstance(element, ui.label)]


@pytest.mark.integration
@pytest.mark.anyio
async def test_a_graph_in_the_file_browser_offers_its_actions_above_the_files(
    user: User, library_system, tmp_path: Path
) -> None:
    from haybale_haystack.panels.file_browser.menu.file import OpenInHaystackMenuPanel
    from haybale_studio.panels.file_browser.menu.file import OpenInFileViewerMenuPanel

    graph = tmp_path / "demo.haywire"
    graph.write_text("{}")

    rows = await _menu_rows(user, library_system.injector.get(PanelRegistry), graph, graph_menu=False)

    assert rows.index(_label(OpenInHaystackMenuPanel)) < rows.index(_label(OpenInFileViewerMenuPanel))


@pytest.mark.integration
@pytest.mark.anyio
async def test_a_graph_listed_elsewhere_offers_its_actions_only(
    user: User, library_system, tmp_path: Path
) -> None:
    """An example's raw file means nothing to a user: no file viewer, no editor."""
    from haybale_haystack.panels.file_browser.menu.file import OpenInHaystackMenuPanel
    from haybale_studio.panels.file_browser.menu.file import OpenInFileViewerMenuPanel

    graph = tmp_path / "demo.haywire"
    graph.write_text("{}")

    rows = await _menu_rows(user, library_system.injector.get(PanelRegistry), graph, graph_menu=True)

    assert _label(OpenInHaystackMenuPanel) in rows
    assert _label(OpenInFileViewerMenuPanel) not in rows
