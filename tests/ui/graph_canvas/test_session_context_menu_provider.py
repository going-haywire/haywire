"""What the rows of the canvas, edge and selection menus do, where ``test_canvas_handlers`` does not show it.

The canvas menu's toolbar pastes at the point clicked (the browser reads the OS clipboard, so the
server asks it to, with that point), fits the view to the graph, and opens the New Node wizard,
which places the node at that point. A menu opened by a link dragged onto empty canvas holds the
link: a node picked from it is wired to the link, and closing it without a pick lets the drag go
on. The edge menu deletes its edge, and reconnects it: the drag starts from the end away from the
click, or from the other end when that one's pin is gone, and the row is greyed when neither end
has a pin. The selection menu's Copy puts the selection in the session's clipboard; the selection
toolbar's Fold folds a half-folded selection whole, and leaves out a node removed meanwhile.

How a menu opens, draws and lets go is
``tests/ui/test_canvas_handlers/test_session_context_menu_provider.py``; which menu a right-click
opens is ``test_context_menu_handlers.py`` beside it. A real graph editor
(``tests/graph_editor/real_editor.py``) receives each right-click as the canvas sends it; the test
clicks a row, found by its icon, and reads the graph, the session, and what the server sent the
browser.
"""

from __future__ import annotations

from typing import Any

import pytest
from nicegui import ui
from nicegui.testing.user_interaction import UserInteraction

from haybale_graph_editor.panels.graph.menu.edge.edge import InsertRerouteMenuPanel, ReconnectEdgeMenuPanel
from haybale_graph_editor.states.edit_state import EditState
from haywire.api.workbench import hui
from haywire.core.access import AccessTier
from haywire.core.node.promotion import promote_setting, remove_port
from haywire.core.types.enums import PortType
from haywire.ui.components.graph.event_definitions import (
    ContextMenuCanvasEvent,
    ContextMenuEdgeEvent,
    ContextMenuSelectedEvent,
)
from haywire.ui.components.popup.popup import Popup
from tests.graph_editor.real_editor import (
    OpenGraph,
    Studio,
    browser_sends,
    open_graph_editor,
    record_browser,
)
from tests.graph_editor.test_canvas_event_gating import _open_popups
from tests.graph_editor.test_collapse_toolbar_button import _fold
from tests.graph_editor.test_selection_toolbar_provider import _icon_of, _is_row, _rows, _toolbar
from tests.ui.test_canvas_handlers.test_context_menu_handlers import _names
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_ADD = "haybale-testing:node:AddFloatProbeNode"  # inlets value_a, value_b; outlet result
_ANNOTATION = "haywire-core:node:AnnotationNode"  # grows a pin of the user's for each link
_SETTINGS = "haybale-testing:node:SettingsProbeNode"
_CLICK: dict[str, Any] = {"screenX": 10, "screenY": 20, "canvasX": 300, "canvasY": 400}


def _wired(entry: Any) -> None:
    a, b = entry.graph.node_wrappers
    assert entry.editor.create_edge(a, "result", b, "value_a")


def _noted(entry: Any) -> None:
    """A ``prepare`` linking the first Annotation to the second."""
    a, b = entry.graph.node_wrappers
    assert entry.editor.create_edge(a, "bottom_0", b, "top_0")


async def _opened(user: Any, studio: Studio, node: str = _ADD, prepare: Any = _wired) -> OpenGraph:
    """Two nodes joined by an edge."""
    opened = await open_graph_editor(user, studio, nodes=[node, node], prepare=prepare)
    opened.entry.graph.force_validation()  # the studio's tick has run since the graph was made
    return opened


async def _menu(user: Any, event: Any) -> Popup:
    browser_sends(user, event)
    assert await eventually(lambda: len(_open_popups(user)) == 1)
    (menu,) = _open_popups(user)
    return menu


def _click(user: Any, element: Any) -> None:
    UserInteraction(user, {element}, None).click()


def _button(menu: Popup, icon: str) -> Any:
    """The toolbar button showing ``icon`` that a click reaches."""
    (button,) = [
        el
        for el in menu.descendants()
        if el.props.get("icon") == icon and el.style.get("pointer-events") != "none"
    ]
    return button


def _reconnect_row(menu: Popup) -> Any:
    """The Reconnect row, greyed or not: of the rows showing the edge icon, the one its order places."""
    rows = [el for el in menu.descendants() if _is_row(el) and _icon_of(el) == hui.icon.edge]
    panels = sorted([ReconnectEdgeMenuPanel, InsertRerouteMenuPanel], key=lambda p: p.class_identity.order)
    assert len(rows) == len(panels)
    return rows[panels.index(ReconnectEdgeMenuPanel)]


def _edge(opened: OpenGraph) -> Any:
    (edge,) = opened.entry.graph.edge_wrappers.values()
    return edge


# ---------------------------------------------------------------------------
# the canvas menu's toolbar
# ---------------------------------------------------------------------------


async def test_paste_asks_the_browser_for_the_clipboard_at_the_point_clicked(studio_user, studio):
    """Only the browser can read the OS clipboard; it pastes what it reads where the server says."""
    await _opened(studio_user, studio)
    log = record_browser(studio_user)

    _click(studio_user, _button(await _menu(studio_user, ContextMenuCanvasEvent(**_CLICK)), hui.icon.paste))

    (asked,) = log.of_type("syncRequestClipboardPaste")
    assert (asked["canvasX"], asked["canvasY"]) == (300, 400)


async def test_focus_fits_the_view_to_the_graph(studio_user, studio):
    await _opened(studio_user, studio)
    log = record_browser(studio_user)

    _click(
        studio_user,
        _button(await _menu(studio_user, ContextMenuCanvasEvent(**_CLICK)), hui.icon.focus_graph),
    )

    assert [method for _el, method, _args in log.calls if method == "fitToContent"] == ["fitToContent"]


async def test_new_node_opens_the_wizard_for_the_point_clicked(studio_user, studio, tier):
    """The wizard opens only with a place for the new node: the point the canvas was right-clicked."""
    tier(AccessTier.ADMIN)
    await _opened(studio_user, studio)
    menu = await _menu(studio_user, ContextMenuCanvasEvent(**_CLICK))

    _click(studio_user, _button(menu, hui.icon.node_new))

    assert await eventually(lambda: [p for p in _open_popups(studio_user) if p is not menu] != [])


def _dragged_from(opened: OpenGraph) -> dict[str, Any]:
    """What the canvas sends with a right-click made while a link is dragged from the first node's outlet."""
    return {
        "pendingPinId": "result",
        "pendingNodeId": opened.nodes[0],
        "pendingPinDir": "outlet",
        "pendingWire": "*",
    }


def _browser_closes(user: Any, menu: Popup) -> None:
    """Close ``menu`` as the browser does on a click beside it: the component reports the close."""
    UserInteraction(user, {menu}, None).trigger("popupClose")


@pytest.mark.parametrize(("dragged", "resumed"), [(True, 1), (False, 0)], ids=["mid-drag", "no-drag"])
async def test_closing_a_menu_opened_mid_drag_resumes_the_drag(studio_user, studio, dragged, resumed):
    """Released on empty canvas, the link waits behind the menu; closed without a pick, it goes on."""
    opened = await _opened(studio_user, studio)
    drag = _dragged_from(opened) if dragged else {}
    menu = await _menu(studio_user, ContextMenuCanvasEvent(**_CLICK, **drag))
    log = record_browser(studio_user)

    _browser_closes(studio_user, menu)

    assert len(log.of_type("syncEdgeConnectResume")) == resumed


async def test_a_node_picked_mid_drag_takes_the_link_and_the_drag_ends(studio_user, studio):
    opened = await _opened(studio_user, studio)
    label = opened.entry.graph.get_node_wrapper(opened.nodes[0]).node.class_identity.label
    menu = await _menu(studio_user, ContextMenuCanvasEvent(**_CLICK, **_dragged_from(opened)))
    log = record_browser(studio_user)
    before = set(opened.entry.graph.node_wrappers)

    (item,) = [el for el in menu.descendants() if isinstance(el, ui.menu_item) and _names(el, label)]
    _click(studio_user, item)
    if menu.is_open:
        _browser_closes(studio_user, menu)

    (new,) = set(opened.entry.graph.node_wrappers) - before
    assert any(e.sink_node_id == new for e in opened.entry.graph.edge_wrappers.values()), "wired to the link"
    assert log.of_type("syncEdgeConnectResume") == []


# ---------------------------------------------------------------------------
# the edge menu
# ---------------------------------------------------------------------------


async def test_delete_removes_the_edge_and_leaves_its_nodes(studio_user, studio):
    opened = await _opened(studio_user, studio)
    menu = await _menu(studio_user, ContextMenuEdgeEvent(**_CLICK, edge_id=_edge(opened).edge_id))

    (delete,) = _rows(menu, hui.icon.delete)
    _click(studio_user, delete)

    assert opened.entry.graph.edge_wrappers == {}
    assert set(opened.entry.graph.node_wrappers) == set(opened.nodes)


async def _reconnect(user: Any, opened: OpenGraph, *, at_sink_end: bool) -> list[dict[str, Any]]:
    """Right-click the edge near one end and click Reconnect; what the browser is told to drag."""
    edge = _edge(opened)
    log = record_browser(user)
    menu = await _menu(user, ContextMenuEdgeEvent(**_CLICK, edge_id=edge.edge_id, atSinkEnd=at_sink_end))
    _click(user, _reconnect_row(menu))
    assert opened.entry.graph.get_edge_wrapper(edge.edge_id) is not None, "it stays until the browser drags"
    return [
        {key: asked[key] for key in ("edge_id", "anchorNodeId", "anchorPinId", "anchorEnd")}
        for asked in log.of_type("syncEdgeReconnect")
    ]


@pytest.mark.parametrize(
    ("at_sink_end", "anchor"),
    [(True, (0, "result", "outlet")), (False, (1, "value_a", "inlet"))],
    ids=["clicked-near-the-inlet", "clicked-near-the-outlet"],
)
async def test_reconnect_drags_the_end_clicked_from_the_other_end(studio_user, studio, at_sink_end, anchor):
    """The anchor keeps its role in the edge: the new edge keeps that end."""
    opened = await _opened(studio_user, studio)
    node, pin, end = anchor

    asked = await _reconnect(studio_user, opened, at_sink_end=at_sink_end)

    edge = _edge(opened).edge_id
    assert asked == [
        {"edge_id": edge, "anchorNodeId": opened.nodes[node], "anchorPinId": pin, "anchorEnd": end}
    ]


async def test_reconnect_from_an_end_whose_pin_is_gone_drags_from_the_other(studio_user, studio):
    """The edge is drawn to the ghost of the removed pin; anchoring there would lose it."""
    opened = await _opened(studio_user, studio, _ANNOTATION, _noted)
    a, b = opened.nodes
    assert remove_port(opened.entry.graph.get_node_wrapper(b).node, "top_0")
    opened.entry.graph.force_validation()

    asked = await _reconnect(studio_user, opened, at_sink_end=False)

    assert [(x["anchorNodeId"], x["anchorPinId"], x["anchorEnd"]) for x in asked] == [
        (a, "bottom_0", "outlet")
    ]


async def test_reconnect_is_greyed_when_neither_end_has_a_pin(studio_user, studio):
    opened = await _opened(studio_user, studio, _ANNOTATION, _noted)
    a, b = opened.nodes
    assert remove_port(opened.entry.graph.get_node_wrapper(a).node, "bottom_0")
    assert remove_port(opened.entry.graph.get_node_wrapper(b).node, "top_0")
    opened.entry.graph.force_validation()

    menu = await _menu(studio_user, ContextMenuEdgeEvent(**_CLICK, edge_id=_edge(opened).edge_id))

    assert "hw-disabled" in _reconnect_row(menu).classes


def _from_a_setting(entry: Any) -> None:
    """A ``prepare``: an edge out of a setting promoted to an outlet, whose mode the connection fixes."""
    probe, add = entry.graph.node_wrappers.values()
    promote_setting(probe.node, "example", "example_float", direction=PortType.OUTLET)
    pid = type(probe.node.example).__dict__["example_float"].storage_key
    assert entry.editor.create_edge(probe.node_id, pid, add.node_id, "value_a")


@pytest.mark.parametrize(
    ("nodes", "prepare", "greyed"),
    [((_SETTINGS, _ADD), _from_a_setting, True), ((_ADD, _ADD), _wired, False)],
    ids=["fixed", "free"],
)
async def test_propagation_is_greyed_on_an_edge_whose_connection_fixes_it(
    studio_user, studio, nodes, prepare, greyed
):
    opened = await open_graph_editor(studio_user, studio, nodes=list(nodes), prepare=prepare)
    opened.entry.graph.force_validation()
    menu = await _menu(studio_user, ContextMenuEdgeEvent(**_CLICK, edge_id=_edge(opened).edge_id))

    (row,) = [
        el
        for el in menu.descendants()
        if _is_row(el) and _icon_of(el) in (hui.icon.edge_lazy, hui.icon.edge_eager)
    ]

    assert ("hw-disabled" in row.classes) is greyed


# ---------------------------------------------------------------------------
# the selection menu
# ---------------------------------------------------------------------------


async def test_copy_puts_the_selection_the_menu_was_opened_on_in_the_clipboard(studio_user, studio):
    opened = await _opened(studio_user, studio)
    edit = opened.session.context.data[EditState]
    selected = ContextMenuSelectedEvent(
        **_CLICK, selectedNodes=opened.nodes, selectedEdges=[_edge(opened).edge_id]
    )
    menu = await _menu(studio_user, selected)

    (copy,) = _rows(menu, hui.icon.copy)
    _click(studio_user, copy)

    assert set(edit.clipboard.payload["nodes"]) == set(opened.nodes)
    assert set(edit.clipboard.payload["edges"]) == {_edge(opened).edge_id}


def _folded(opened: OpenGraph) -> list[bool]:
    return [opened.entry.graph.get_node_wrapper(n).node.props.collapsed for n in opened.nodes]


def _first_folded(entry: Any) -> None:
    """A ``prepare``: two nodes saved with only the first folded."""
    _wired(entry)
    first = next(iter(entry.graph.node_wrappers.values()))
    first.node.props.collapsed = True


async def test_a_half_folded_selection_is_folded_whole(studio_user, studio):
    """Read as unfolded, a mixed selection folds on the first press rather than unfolding its folded half."""
    opened = await _opened(studio_user, studio, prepare=_first_folded)
    assert _folded(opened) == [True, False]
    button = _fold(await _toolbar(studio_user, *opened.nodes))

    assert _icon_of(button) == hui.icon.node_collapse
    _click(studio_user, button)

    assert _folded(opened) == [True, True]


async def test_a_node_removed_under_an_open_toolbar_is_left_out_of_the_fold(studio_user, studio):
    """Another view of the graph can remove a selected node while this toolbar stays open."""
    opened = await _opened(studio_user, studio)
    kept, gone = opened.nodes
    button = _fold(await _toolbar(studio_user, kept, gone))
    assert opened.entry.editor.remove_elements([gone], [])

    _click(studio_user, button)

    assert opened.entry.graph.get_node_wrapper(kept).node.props.collapsed
