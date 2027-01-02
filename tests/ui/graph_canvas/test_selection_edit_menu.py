"""The selection menu's Develop ▸ Edit Source: the node, skin and theme behind one selected node.

Each row opens a component's source by revealing it, which pops the context slot open. The rows
are for one node alone: skin and theme are per node, so a selection of two nodes, or of a node
and an edge, has no one answer, and the submenu is greyed rather than pointing at either. A node
with no theme of its own has no Theme row; one with no skin of its own shows the default skin,
which is what draws its card.

A real graph editor (``tests/graph_editor/real_editor.py``) opens the menu as the browser's
right-click on a selection does; the test reads its rows, found by their icons, clicks one and
reads the reveal the session publishes.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import pytest
from nicegui.testing.user_interaction import UserInteraction

from haybale_graph_editor.skins.split_skin import SplitNodeSkin
from haywire.api.workbench import hui
from haywire.core.access import AccessTier
from haywire.core.signals import RevealComponentSource
from haywire.ui.components.graph.event_definitions import ContextMenuSelectedEvent, SelectionChangedEvent
from haywire.ui.components.popup.popup import Popup
from tests.graph_editor.real_editor import OpenGraph, Studio, browser_sends, open_graph_editor
from tests.graph_editor.test_canvas_event_gating import _open_popups
from tests.graph_editor.test_selection_toolbar_provider import _icon_of, _is_row, _opens_a_submenu, _rows
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_ADD = "haybale-testing:node:AddFloatProbeNode"  # inlets value_a, value_b; outlet result
_THEME = "haybale-testing:theme:TestNodeTheme"
_AT: dict[str, Any] = {"screenX": 1, "screenY": 2, "canvasX": 3, "canvasY": 4}
_SOURCES = (hui.icon.node, hui.icon.skin, hui.icon.theme)  # the rows Edit Source can hold


def _wired(entry: Any) -> None:
    a, b = entry.graph.node_wrappers
    assert entry.editor.create_edge(a, "result", b, "value_a")


async def _opened(user: Any, studio: Studio, prepare: Any = None) -> OpenGraph:
    """Two adders joined by an edge."""
    return await open_graph_editor(user, studio, nodes=[_ADD, _ADD], prepare=prepare or _wired)


async def _menu(user: Any, nodes: list[str], edges: Sequence[str] = ()) -> Popup:
    """Select ``nodes`` and ``edges`` and right-click them; return the menu that opens."""
    active = {"activeNodeId": nodes[0]} if nodes else {}
    browser_sends(user, SelectionChangedEvent(selectedNodes=nodes, selectedEdges=list(edges), **active))
    browser_sends(user, ContextMenuSelectedEvent(**_AT, selectedNodes=nodes, selectedEdges=list(edges)))
    assert await eventually(lambda: len(_open_popups(user)) == 1)
    (menu,) = _open_popups(user)
    return menu


def _sources(menu: Popup) -> list[str]:
    """The icons of the source rows the menu offers, in order."""
    return [icon for el in menu.descendants() if _is_row(el) and (icon := _icon_of(el)) in _SOURCES]


def _edit_source_greyed(menu: Popup) -> bool:
    """Whether the menu shows Edit Source as a greyed row, which opens nothing."""
    return any(
        _is_row(el)
        and _icon_of(el) == hui.icon.node_source
        and not _opens_a_submenu(el)
        and "hw-disabled" in el.classes
        for el in menu.descendants()
    )


def _revealed_by(user: Any, opened: OpenGraph, menu: Popup, icon: str) -> list[str]:
    """Click the source row showing ``icon``; the keys the session is asked to reveal."""
    heard: list[Any] = []
    opened.session.subscribe(RevealComponentSource, heard.append)
    (row,) = _rows(menu, icon)
    UserInteraction(user, {row}, None).click()
    return [signal.registry_key for signal in heard]


def _props(opened: OpenGraph) -> Any:
    return opened.entry.graph.get_node_wrapper(opened.nodes[0]).node.props


async def test_one_node_offers_its_node_and_skin_rows_in_that_order(studio_user, studio):
    opened = await _opened(studio_user, studio)

    menu = await _menu(studio_user, opened.nodes[:1])

    assert _sources(menu) == [hui.icon.node, hui.icon.skin]
    assert not _edit_source_greyed(menu)


def _edit_source_rows(menu: Popup) -> list[Any]:
    """The Edit Source rows of the menu, greyed or not: the source-icon rows inside its Develop submenu.

    Develop's own anchor shows the same icon; it is the one row that holds the others.
    """
    rows = [el for el in menu.descendants() if _is_row(el) and _icon_of(el) == hui.icon.node_source]
    return [row for row in rows if any(row in other.descendants() for other in rows if other is not row)]


@pytest.mark.parametrize(("held", "offered"), [(AccessTier.EDIT, False), (AccessTier.ADMIN, True)])
async def test_edit_source_is_offered_from_admin_on(studio_user, studio, tier, held, offered):
    """Its rows open the Component Source editor, which needs admin (#657): below it, no row at all."""
    tier(held)
    opened = await _opened(studio_user, studio)

    menu = await _menu(studio_user, opened.nodes[:1])

    assert bool(_edit_source_rows(menu)) is offered
    assert bool(_sources(menu)) is offered


async def test_a_node_with_a_theme_of_its_own_offers_it_last(studio_user, studio):
    opened = await _opened(studio_user, studio)
    _props(opened).node_theme = _THEME

    menu = await _menu(studio_user, opened.nodes[:1])

    assert _sources(menu) == [hui.icon.node, hui.icon.skin, hui.icon.theme]
    assert _revealed_by(studio_user, opened, menu, hui.icon.theme) == [_THEME]


@pytest.mark.parametrize(("nodes", "edges"), [(2, 0), (1, 1)])
async def test_a_selection_of_more_than_one_node_greys_edit_source(studio_user, studio, nodes, edges):
    """Two nodes, or a node and an edge: no one node's components to show."""
    opened = await _opened(studio_user, studio)
    selected_edges = list(opened.entry.graph.edge_wrappers)[:edges]

    menu = await _menu(studio_user, opened.nodes[:nodes], selected_edges)

    assert _sources(menu) == []
    assert _edit_source_greyed(menu)


async def test_the_node_row_reveals_the_nodes_class(studio_user, studio):
    opened = await _opened(studio_user, studio)

    menu = await _menu(studio_user, opened.nodes[:1])

    assert _revealed_by(studio_user, opened, menu, hui.icon.node) == [_ADD]


async def test_the_skin_row_reveals_the_nodes_own_skin(studio_user, studio):
    opened = await _opened(studio_user, studio)
    split = SplitNodeSkin.class_identity.registry_key
    _props(opened).skin = split

    menu = await _menu(studio_user, opened.nodes[:1])

    assert _revealed_by(studio_user, opened, menu, hui.icon.skin) == [split]


async def test_the_skin_row_of_a_graph_saved_with_no_skin_reveals_the_default_skin(studio_user, studio):
    """The default skin is what draws such a node's card, so the row shows it rather than vanishing."""

    def saved_with_no_skin(entry: Any) -> None:
        _wired(entry)
        entry.graph.props.default_skin = ""

    opened = await _opened(studio_user, studio, prepare=saved_with_no_skin)
    assert _props(opened).skin == ""
    default = studio.library_service.get_skin_registry().get_default_skin_registry_key()

    menu = await _menu(studio_user, opened.nodes[:1])

    assert default
    assert _revealed_by(studio_user, opened, menu, hui.icon.skin) == [default]
