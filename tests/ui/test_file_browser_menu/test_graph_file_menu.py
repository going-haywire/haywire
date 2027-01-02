"""The graph-file menu: a graph's actions, in the file browser's menu and on its own (#506).

The file browser's menu shows them on top of the file's own entries; a list of graphs elsewhere
(Component Detail's and the Library Detail's examples) opens them alone, without the file's
entries. The expected behaviour is ``GraphFileMenu``'s docstring and ``GraphFileSectionPanel``'s,
and haybale-haystack's ``OpenInHaystackMenuPanel`` (its row loads the graph into the haystack and
reveals no editor).

The menus are built from the panels the barn's libraries register, since which rows a menu holds
is decided by the whole tree: the surface gates, the hosting panel, the panels' polls and tiers.
The graph is a real ``.haywire`` file under ``tmp_path``, in a real session. The file browser's
menu is the Files editor's (``on_files.py``); a list elsewhere opens its menu as Component Detail
does, through the session's ``SessionFileMenuProvider.on_graph_context``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from nicegui import ui
from nicegui.testing import User

from haybale_haystack.states.haystack_state import HaystackState
from haybale_studio.states.file_browser_state import FileBrowserState
from haywire.core.signals import Reveal
from tests.graph_editor.real_editor import Studio
from tests.haystack.real_haystack import graph_file
from tests.ui.test_file_browser_menu.on_files import Menu, open_files, right_click, the_open_menu
from tests.ui.widget.on_page import click

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


def _in_the_haystack(studio: Studio) -> list[Path]:
    """The files of the graphs the session's haystack holds."""
    return [entry.path for entry in studio.session.context.app_data[HaystackState].all_entries()]


def _reveals(studio: Studio) -> list[Any]:
    heard: list[Any] = []
    studio.session.subscribe(Reveal, heard.append)
    return heard


async def _open_elsewhere(user: User, studio: Studio, graph: Path) -> Menu | None:
    """Open the graph-file menu on ``graph`` as a list of graphs outside the file browser does."""
    from haybale_studio.editors.file_browser_menu.provider import SessionFileMenuProvider

    context = studio.session.context

    @ui.page("/")
    def _page() -> None:
        provider = SessionFileMenuProvider(
            context=context, session=context.session, panel_registry=context.app.panel_registry
        )
        ui.button("examples").on("click", lambda: provider.on_graph_context(pos=(40, 60), path=graph))

    await user.open("/")
    await user.should_see("examples")
    user.find("examples").click()
    return the_open_menu(user)


@pytest.mark.parametrize("name", ["demo.haywire", "DEMO.HAYWIRE"])
async def test_a_graph_in_the_file_browser_offers_its_actions_above_the_files(
    user: User, studio: Studio, tmp_path: Path, name: str, tier
) -> None:
    """The top row loads the graph into the haystack; the file's own rows (the File Viewer) follow.

    At admin, which the Files menu's rows need (#657).
    """
    from haybale_studio.editors.file_viewer import FileViewerEditor
    from haywire.core.access import AccessTier

    tier(AccessTier.ADMIN)
    graph = graph_file(tmp_path / name)
    tree = await open_files(user, studio)
    heard = _reveals(studio)

    top = right_click(user, tree, graph)
    assert top is not None
    click(user, top.rows[0])
    assert _in_the_haystack(studio) == [graph]
    assert heard == []

    bottom = right_click(user, tree, graph)
    assert bottom is not None
    click(user, bottom.rows[-1])
    assert [reveal.editor for reveal in heard] == [FileViewerEditor]


async def test_a_graph_listed_elsewhere_offers_its_actions_only(
    user: User, studio: Studio, tmp_path: Path
) -> None:
    """An example's raw file means nothing to a user: no file viewer, no editor."""
    graph = graph_file(tmp_path / "demo.haywire")
    heard = _reveals(studio)

    menu = await _open_elsewhere(user, studio, graph)
    assert menu is not None
    assert studio.session.context.data[FileBrowserState].right_clicked_file == graph
    for index in range(len(menu.rows)):  # a row's click closes the menu, so each is opened again
        if index:
            menu = await _open_elsewhere(user, studio, graph)
            assert menu is not None
        click(user, menu.rows[index])

    assert _in_the_haystack(studio) == [graph]
    assert heard == []  # no row opens an editor on the file


async def test_a_viewers_graph_menu_opens_nothing_and_holds_nothing(
    user: User, studio: Studio, tmp_path: Path, tier
) -> None:
    """Loading into the haystack needs the edit tier; with no row left, no menu opens, and the file goes."""
    from haywire.core.access import AccessTier

    graph = graph_file(tmp_path / "demo.haywire")
    tier(AccessTier.VIEW)

    assert await _open_elsewhere(user, studio, graph) is None
    assert studio.session.context.data[FileBrowserState].right_clicked_file is None
