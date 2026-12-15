"""A canvas menu draws the rows that apply, opens only if one drew, and lets go of its subject when it ends.

A right-click makes its edge or pin the session's active one for the menu's rows to act on; the
gesture ends when the menu closes, or at once when the menu has nothing to show, and the session
lets go of them. A real graph editor (``tests/graph_editor/real_editor.py``) receives each
right-click as the canvas sends it, with the studio's own panels; the test reads the menu and the
session's edit state.
"""

from __future__ import annotations

import logging
from typing import Any

import pytest
from nicegui.testing.user_interaction import UserInteraction

from haybale_graph_editor.states.edit_state import EditState
from haywire.api.workbench import hui
from haywire.ui.components.graph.event_definitions import (
    ContextMenuEdgeEvent,
    ContextMenuPortEvent,
    ContextMenuSelectedEvent,
    ContextMenuSurfaceEvent,
    SelectionChangedEvent,
)
from haywire.ui.components.popup.popup import Popup
from tests.graph_editor.real_editor import OpenGraph, browser_sends, open_graph_editor
from tests.graph_editor.test_canvas_event_gating import _open_popups
from tests.graph_editor.test_selection_toolbar_provider import _rows
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_ADD = "haybale-testing:node:AddFloatProbeNode"  # inlets value_a, value_b; outlet result; no settings
_AT: dict[str, Any] = {"screenX": 1, "screenY": 2, "canvasX": 3, "canvasY": 4}
_CONTEXT_MENU_LOGGER = "haybale_graph_editor.editors.graph_canvas.handlers.context_menu"


def _wired(entry: Any) -> None:
    a, b = entry.graph.node_wrappers
    assert entry.editor.create_edge(a, "result", b, "value_a")


async def _opened(user: Any, studio: Any) -> OpenGraph:
    """Two adders joined by an edge."""
    opened = await open_graph_editor(user, studio, nodes=[_ADD, _ADD], prepare=_wired)
    opened.entry.graph.force_validation()  # the studio's tick has run since the graph was made
    return opened


def _edit(opened: OpenGraph) -> Any:
    return opened.session.context.data[EditState]


def _edge(opened: OpenGraph) -> str:
    (edge,) = opened.entry.graph.edge_wrappers
    return edge


async def _menu(user: Any) -> Popup:
    assert await eventually(lambda: len(_open_popups(user)) == 1)
    (menu,) = _open_popups(user)
    return menu


def _popups_on_the_page(user: Any) -> int:
    return len([el for el in user.client.elements.values() if isinstance(el, Popup)])


def _browser_closes(user: Any, menu: Popup) -> None:
    """Close ``menu`` as the browser does on a click beside it: the component reports the close."""
    UserInteraction(user, {menu}, None).trigger("popupClose")  # NiceGUI keeps the event name camel-cased


@pytest.mark.parametrize(("count", "offered"), [(1, False), (2, True)])
async def test_a_menu_draws_the_rows_that_apply_and_leaves_out_the_rest(studio_user, studio, count, offered):
    """Collapse to Group applies to two nodes or more; the menu of one node leaves its row out."""
    opened = await _opened(studio_user, studio)

    browser_sends(
        studio_user, ContextMenuSelectedEvent(**_AT, selectedNodes=opened.nodes[:count], selectedEdges=[])
    )

    menu = await _menu(studio_user)
    assert _rows(menu, hui.icon.copy), "the menu drew its rows"
    assert bool(_rows(menu, hui.icon.subgraph)) is offered


async def test_a_right_click_with_nothing_selected_opens_no_menu(studio_user, studio):
    await _opened(studio_user, studio)
    popups = _popups_on_the_page(studio_user)

    browser_sends(studio_user, ContextMenuSelectedEvent(**_AT, selectedNodes=[], selectedEdges=[]))

    assert _open_popups(studio_user) == []
    assert _popups_on_the_page(studio_user) == popups, "nothing was built for it either"


async def test_closing_a_menu_lets_go_of_the_edge_it_was_about(studio_user, studio):
    opened = await _opened(studio_user, studio)
    browser_sends(studio_user, ContextMenuEdgeEvent(**_AT, edge_id=_edge(opened)))
    menu = await _menu(studio_user)
    assert _edit(opened).active_edge is not None

    _browser_closes(studio_user, menu)

    assert _edit(opened).active_edge is None


async def test_closing_a_menu_lets_go_of_the_pin_it_was_about(studio_user, studio):
    opened = await _opened(studio_user, studio)
    browser_sends(studio_user, ContextMenuPortEvent(**_AT, nodeId=opened.nodes[0], portId="value_b"))
    menu = await _menu(studio_user)
    assert _edit(opened).active_port is not None

    _browser_closes(studio_user, menu)

    assert _edit(opened).active_port is None


@pytest.mark.parametrize("surface_id", ["pin", "settings"])  # its gate is shut; it draws nothing
async def test_a_menu_with_nothing_to_draw_leaves_no_popup_and_lets_go_at_once(
    studio_user, studio, surface_id
):
    """The page names a surface that has nothing for this node: the gesture ends there and then."""
    opened = await _opened(studio_user, studio)
    edge = _edge(opened)
    browser_sends(
        studio_user, SelectionChangedEvent(selectedNodes=[], selectedEdges=[edge], activeEdgeId=edge)
    )
    assert _edit(opened).active_edge is not None
    popups = _popups_on_the_page(studio_user)

    browser_sends(studio_user, ContextMenuSurfaceEvent(**_AT, nodeId=opened.nodes[0], surfaceId=surface_id))

    assert _open_popups(studio_user) == []
    assert _popups_on_the_page(studio_user) == popups, "the popup built for it was deleted"
    assert _edit(opened).active_edge is None


async def test_a_surface_that_hands_its_panels_no_verbs_opens_with_them_drawn(studio_user, studio):
    """The Node inspector's surface declares no verbs; named by the page, it still opens as a menu."""
    opened = await _opened(studio_user, studio)

    browser_sends(studio_user, ContextMenuSurfaceEvent(**_AT, nodeId=opened.nodes[0], surfaceId="node"))

    menu = await _menu(studio_user)
    assert list(menu.content.descendants()), "its panels drew"


async def test_a_surface_the_page_names_that_does_not_exist_opens_nothing_and_is_logged(
    studio_user, studio, caplog
):
    """No fallback: an id that names no surface opens no menu, not some default one."""
    opened = await _opened(studio_user, studio)

    with caplog.at_level(logging.WARNING, logger=_CONTEXT_MENU_LOGGER):
        browser_sends(
            studio_user, ContextMenuSurfaceEvent(**_AT, nodeId=opened.nodes[0], surfaceId="no_such_surface")
        )

    assert _open_popups(studio_user) == []
    assert any("no_such_surface" in record.getMessage() for record in caplog.records)
