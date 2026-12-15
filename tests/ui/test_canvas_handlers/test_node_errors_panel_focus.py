"""A node's errors, shown in the selection menu and in the Properties editor's Node tab.

Both panels read the selection's active node, not the selection as a whole: right-clicking two
failed nodes shows the errors of one of them. A real graph editor
(``tests/graph_editor/real_editor.py``) gets the selection and the right-click as the browser
sends them; the node's error is the one a failed run leaves in its state. An error is drawn as a
button naming its category, which opens its details.
"""

from __future__ import annotations

from typing import Any

import pytest

from haybale_graph_editor.panels.properties.introspect.node import NodeErrorsPanel, NodeInfoPanel
from haywire.api.workbench import hui
from haywire.core.errors import HaywireException
from haywire.ui.components.graph.event_definitions import ContextMenuSelectedEvent, SelectionChangedEvent
from haywire.ui.components.popup.popup import Popup
from tests.graph_editor.real_editor import OpenGraph, browser_sends, open_graph_editor, open_with_inspector
from tests.graph_editor.test_canvas_event_gating import _open_popups
from tests.graph_editor.test_selection_toolbar_provider import _rows
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_PRINT = "haybale-testing:node:PrintProbeNode"
_AT: dict[str, Any] = {"screenX": 1, "screenY": 2, "canvasX": 3, "canvasY": 4}
_CATEGORY = "probe failure"


def _fail(opened: OpenGraph, node_id: str) -> None:
    """Leave the error a failed run leaves on ``node_id``."""
    state = opened.entry.graph.get_node_wrapper(node_id).state
    state.error_runtime = HaywireException.create(message="the probe failed", category=_CATEGORY)


def _errors_shown(within: Any) -> list[Any]:
    """The error buttons drawn under ``within``: one per error, each naming its category."""
    return [
        el
        for el in within.descendants()
        if el.props.get("icon") == hui.icon.debug and getattr(el, "text", None) == _CATEGORY
    ]


async def _right_click(user: Any, selected: list[str], active: str) -> Popup:
    """Select ``selected`` with ``active`` the active node, right-click them; return the menu."""
    browser_sends(user, SelectionChangedEvent(selectedNodes=selected, selectedEdges=[], activeNodeId=active))
    return await _right_click_selection(user, selected)


async def _right_click_selection(user: Any, selected: list[str]) -> Popup:
    """Right-click ``selected`` as the browser reports it, with no selection change first."""
    browser_sends(user, ContextMenuSelectedEvent(**_AT, selectedNodes=selected, selectedEdges=[]))
    assert await eventually(lambda: len(_open_popups(user)) == 1)
    (menu,) = _open_popups(user)
    assert _rows(menu, hui.icon.copy), "the menu has drawn its rows"
    return menu


async def test_the_selection_menu_shows_the_errors_of_a_failed_node(studio_user, studio):
    opened = await open_graph_editor(studio_user, studio, nodes=[_PRINT])
    (node,) = opened.nodes
    _fail(opened, node)

    menu = await _right_click(studio_user, [node], node)

    assert len(_errors_shown(menu)) == 1


async def test_the_selection_menu_shows_no_errors_for_a_sound_node(studio_user, studio):
    opened = await open_graph_editor(studio_user, studio, nodes=[_PRINT])
    (node,) = opened.nodes

    menu = await _right_click(studio_user, [node], node)

    assert _errors_shown(menu) == []


async def test_the_selection_menu_shows_one_nodes_errors_not_the_selections(studio_user, studio):
    """Two failed nodes right-clicked together show one node's errors: the menu is about one node."""
    opened = await open_graph_editor(studio_user, studio, nodes=[_PRINT, _PRINT])
    first, second = opened.nodes
    _fail(opened, first)
    _fail(opened, second)

    menu = await _right_click(studio_user, [first, second], second)

    assert len(_errors_shown(menu)) == 1


async def test_the_selection_menu_shows_the_active_nodes_errors_not_another_selected_nodes(
    studio_user, studio
):
    """A failed node right-clicked with a sound active one shows no errors: the menu is the active node's.

    Regression test for #539: the menu picked its node from set order, so either node's errors
    showed, and which one could change from one run to the next.
    """
    opened = await open_graph_editor(studio_user, studio, nodes=[_PRINT, _PRINT])
    failed, sound = opened.nodes
    _fail(opened, failed)

    menu = await _right_click(studio_user, [failed, sound], sound)

    assert _errors_shown(menu) == []


async def test_a_right_click_outside_the_active_node_shows_the_first_selected_node_in_graph_order(
    studio_user, studio
):
    """With the active node not right-clicked, the menu is about the first selected node in graph order.

    The browser lists the selection in its own order, here the reverse of the graph's. Regression
    test for #539.
    """
    opened = await open_graph_editor(studio_user, studio, nodes=[_PRINT, _PRINT, _PRINT])
    failed, sound, elsewhere = opened.nodes
    _fail(opened, failed)
    browser_sends(
        studio_user,
        SelectionChangedEvent(selectedNodes=[elsewhere], selectedEdges=[], activeNodeId=elsewhere),
    )

    menu = await _right_click_selection(studio_user, [sound, failed])

    assert len(_errors_shown(menu)) == 1


async def test_the_node_tab_shows_the_errors_of_the_selected_node(studio_user, studio):
    opened, inspector = await open_with_inspector(studio_user, studio, nodes=[_PRINT])
    (node,) = opened.nodes
    _fail(opened, node)

    browser_sends(
        studio_user, SelectionChangedEvent(selectedNodes=[node], selectedEdges=[], activeNodeId=node)
    )
    await inspector.show(studio_user, hui.icon.node)

    assert await eventually(lambda: inspector.section(NodeErrorsPanel) is not None)
    assert len(_errors_shown(inspector.section(NodeErrorsPanel))) == 1


async def test_the_node_tab_has_no_errors_section_for_a_sound_node(studio_user, studio):
    opened, inspector = await open_with_inspector(studio_user, studio, nodes=[_PRINT])
    (node,) = opened.nodes

    browser_sends(
        studio_user, SelectionChangedEvent(selectedNodes=[node], selectedEdges=[], activeNodeId=node)
    )
    await inspector.show(studio_user, hui.icon.node)

    assert await eventually(lambda: inspector.section(NodeInfoPanel) is not None), "the Node tab is drawn"
    assert inspector.section(NodeErrorsPanel) is None
