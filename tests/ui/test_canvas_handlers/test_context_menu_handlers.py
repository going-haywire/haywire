"""A right-click opens the menu of what was clicked: the canvas, an edge, or the selection.

A real graph editor (``tests/graph_editor/real_editor.py``) receives each right-click as the
canvas's Vue component sends it, and the test reads the menu that opened (where it opened, the
rows it shows) and what a row does.
"""

from __future__ import annotations

from typing import Any

import pytest
from nicegui import ui
from nicegui.testing.user_interaction import UserInteraction

from haywire.api.workbench import hui
from haywire.core.types.enums import Propagation
from haywire.ui.components.graph.event_definitions import (
    ContextMenuCanvasEvent,
    ContextMenuEdgeEvent,
    ContextMenuSelectedEvent,
    SelectionChangedEvent,
)
from haywire.ui.components.popup.popup import Popup
from tests.graph_editor.real_editor import OpenGraph, browser_sends, open_graph_editor
from tests.graph_editor.test_canvas_event_gating import _open_popups
from tests.graph_editor.test_selection_toolbar_provider import _icon_of, _is_row, _rows
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_ADD = "haybale-testing:node:AddFloatProbeNode"  # inlets value_a, value_b; outlet result


def _wired(entry: Any) -> None:
    """A ``prepare`` feeding both inlets of the second adder from the first: one eager edge, one lazy."""
    a, b = entry.graph.node_wrappers
    assert entry.editor.create_edge(a, "result", b, "value_a")
    assert entry.editor.create_edge(a, "result", b, "value_b")
    lazy = next(e for e in entry.graph.edge_wrappers.values() if e.inlet_port_id == "value_b")
    assert entry.editor.set_edge_propagation(lazy.edge_id, Propagation.LAZY)


async def _opened(user: Any, studio: Any, *, wired: bool = False) -> OpenGraph:
    opened = await open_graph_editor(user, studio, nodes=[_ADD, _ADD], prepare=_wired if wired else None)
    opened.entry.graph.force_validation()  # the studio's tick has run since the graph was made
    return opened


async def _menu(user: Any) -> Popup:
    assert await eventually(lambda: len(_open_popups(user)) == 1)
    (menu,) = _open_popups(user)
    return menu


def _names(item: Any, label: str) -> bool:
    """Whether the menu item ``item`` offers the node labelled ``label``, not a category holding it."""
    inside = list(item.descendants())
    if any(isinstance(el, ui.menu_item) for el in inside):
        return False
    return any(getattr(el, "text", "").endswith(f" {label}") for el in inside)


def _edge_to(opened: OpenGraph, inlet: str) -> str:
    return next(e.edge_id for e in opened.entry.graph.edge_wrappers.values() if e.inlet_port_id == inlet)


async def test_a_right_click_on_the_canvas_opens_its_menu_where_the_user_clicked(studio_user, studio):
    await _opened(studio_user, studio)

    browser_sends(studio_user, ContextMenuCanvasEvent(screenX=120, screenY=80, canvasX=900, canvasY=700))

    menu = await _menu(studio_user)
    assert (menu.props["initial-x"], menu.props["initial-y"]) == (120, 80)


async def test_a_node_picked_from_the_canvas_menu_lands_where_the_canvas_was_clicked(studio_user, studio):
    opened = await _opened(studio_user, studio)
    label = opened.entry.graph.get_node_wrapper(opened.nodes[0]).node.class_identity.label
    browser_sends(studio_user, ContextMenuCanvasEvent(screenX=120, screenY=80, canvasX=900, canvasY=700))
    menu = await _menu(studio_user)
    before = set(opened.entry.graph.node_wrappers)

    (item,) = [el for el in menu.descendants() if isinstance(el, ui.menu_item) and _names(el, label)]
    UserInteraction(studio_user, {item}, None).click()

    (new,) = set(opened.entry.graph.node_wrappers) - before
    assert opened.entry.graph.get_node_wrapper(new).node.props.get_position() == (900, 700)


@pytest.mark.parametrize(
    ("inlet", "icon"), [("value_a", hui.icon.edge_eager), ("value_b", hui.icon.edge_lazy)]
)
async def test_a_right_click_on_an_edge_opens_the_menu_of_that_edge(studio_user, studio, inlet, icon):
    """The menu's Propagation row shows the mode of the edge clicked, of two edges in different modes."""
    opened = await _opened(studio_user, studio, wired=True)

    browser_sends(
        studio_user,
        ContextMenuEdgeEvent(screenX=1, screenY=2, canvasX=3, canvasY=4, edge_id=_edge_to(opened, inlet)),
    )

    menu = await _menu(studio_user)
    shown = [_icon_of(el) for el in menu.descendants() if _is_row(el)]
    (other,) = {hui.icon.edge_eager, hui.icon.edge_lazy} - {icon}
    assert icon in shown
    assert other not in shown


async def test_a_right_click_on_an_edge_already_removed_opens_nothing(studio_user, studio):
    """The browser can still show an edge the graph has dropped; its right-click arrives anyway."""
    opened = await _opened(studio_user, studio, wired=True)
    edge = _edge_to(opened, "value_a")
    assert opened.entry.editor.remove_elements([], [edge])

    browser_sends(
        studio_user, ContextMenuEdgeEvent(screenX=1, screenY=2, canvasX=3, canvasY=4, edge_id=edge)
    )

    assert _open_popups(studio_user) == []
    assert studio_user.notify.messages == [], "the right-click raised nothing"


async def test_a_right_click_on_a_selection_opens_its_menu_for_the_nodes_it_names(studio_user, studio):
    """The right-click carries the selection; it wins over an older ``selectionChanged``."""
    opened = await _opened(studio_user, studio)
    first, second = opened.nodes
    browser_sends(
        studio_user, SelectionChangedEvent(selectedNodes=[first], selectedEdges=[], activeNodeId=first)
    )

    browser_sends(
        studio_user,
        ContextMenuSelectedEvent(
            screenX=1, screenY=2, canvasX=3, canvasY=4, selectedNodes=[first, second], selectedEdges=[]
        ),
    )

    menu = await _menu(studio_user)
    (delete,) = _rows(menu, hui.icon.delete)
    UserInteraction(studio_user, {delete}, None).click()

    assert opened.entry.graph.node_wrappers == {}, "the menu's Delete removed both nodes"


async def test_a_second_right_click_replaces_the_open_menu(studio_user, studio):
    """In the browser the right-click reaches the canvas through an open menu, which must close."""
    opened = await _opened(studio_user, studio)
    browser_sends(studio_user, ContextMenuCanvasEvent(screenX=1, screenY=2, canvasX=3, canvasY=4))
    first = await _menu(studio_user)

    browser_sends(
        studio_user,
        ContextMenuSelectedEvent(
            screenX=5, screenY=6, canvasX=7, canvasY=8, selectedNodes=opened.nodes[:1], selectedEdges=[]
        ),
    )

    assert await eventually(lambda: not first.is_open)
    assert len(_open_popups(studio_user)) == 1
