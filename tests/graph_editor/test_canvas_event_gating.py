"""The level mode gates what the browser's canvas sends: gestures, context menus and the toolbar.

A real graph editor (``tests/graph_editor/real_editor.py``) receives each event as the canvas's
Vue component emits it, and the test reads the graph, the session or what the server sent the
browser back. The level mode comes from the principal's tier (``VIEW``, ``OPERATE``, ``EDIT``)
or from the lock.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

from haybale_graph_editor.states.edit_state import EditState
from haywire.core.access import AccessTier, LevelMode, access_provider, set_access_provider
from haywire.core.signals import RevealComponentDocs, SubgraphNavigation, ToggleLock
from haywire.ui.components.graph.event_definitions import (
    ContextMenuCanvasEvent,
    ContextMenuEdgeEvent,
    ContextMenuPortEvent,
    ContextMenuSelectedEvent,
    ContextMenuSurfaceEvent,
    EnterGroupEvent,
    SelectionBoundsEvent,
    SelectionChangedEvent,
    ShowNodeDocsEvent,
    UserCopySelectedEvent,
    UserDragEndEvent,
    UserRemoveEvent,
    UserResizeEndEvent,
)
from haywire.ui.components.popup.popup import Popup
from tests.access_stubs import TierStub
from tests.graph_editor.real_editor import (
    OpenGraph,
    browser_sends,
    canvas_of,
    open_graph_editor,
    record_browser,
)
from tests.ui.user_wait import eventually, quiet

pytestmark = pytest.mark.integration

_TIER = {
    LevelMode.VIEW: AccessTier.VIEW,
    LevelMode.OPERATE: AccessTier.OPERATE,
    LevelMode.EDIT: AccessTier.EDIT,
}
_BELOW_EDIT = [LevelMode.VIEW, LevelMode.OPERATE]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def at_mode(studio_user, studio) -> Iterator[Any]:
    """Open a graph editor whose level is in ``mode``, set by the principal's tier, with one node."""
    previous = access_provider()

    async def open_at(mode: LevelMode) -> tuple[OpenGraph, str]:
        from haywire.barn.builtin.nodes.annotation import AnnotationNode

        set_access_provider(TierStub(lambda _name: _TIER[mode]))
        opened = await open_graph_editor(
            studio_user, studio, nodes=[AnnotationNode.class_identity.registry_key]
        )
        return opened, opened.nodes[0]

    yield open_at
    set_access_provider(previous)


def _count(opened: OpenGraph) -> int:
    return len(opened.entry.graph.node_wrappers)


def _open_popups(user: Any) -> list[Popup]:
    """The menus and toolbars open on the page."""
    return [el for el in user.client.elements.values() if isinstance(el, Popup) and el.is_open]


def _listen(opened: OpenGraph, signal_type: type) -> list[Any]:
    heard: list[Any] = []
    opened.session.subscribe(signal_type, heard.append)
    return heard


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("mode", "removes"), [(LevelMode.VIEW, False), (LevelMode.OPERATE, False), (LevelMode.EDIT, True)]
)
async def test_a_removal_from_the_browser_needs_edit(studio_user, at_mode, mode, removes) -> None:
    opened, node = await at_mode(mode)

    browser_sends(studio_user, UserRemoveEvent(nodes=[node], edges=[]))
    if removes:
        assert await eventually(lambda: _count(opened) == 0)
    else:
        assert await quiet(lambda: _count(opened) == 0, for_s=0.5)


@pytest.mark.anyio
@pytest.mark.parametrize("mode", list(LevelMode))
async def test_a_selection_is_taken_in_every_mode(studio_user, at_mode, mode) -> None:
    """A view or operate session selects too, so Component Docs follows the clicked node."""
    opened, node = await at_mode(mode)

    browser_sends(
        studio_user, SelectionChangedEvent(selectedNodes=[node], selectedEdges=[], activeNodeId=node)
    )
    context = opened.session.context
    assert await eventually(lambda: context.data[EditState].selected_nodes == {node})
    assert context.active_component == opened.entry.graph.get_node_wrapper(node).registry_key


@pytest.mark.anyio
@pytest.mark.parametrize("mode", list(LevelMode))
async def test_show_node_docs_reveals_the_component_in_every_mode(studio_user, at_mode, mode) -> None:
    opened, node = await at_mode(mode)
    revealed = _listen(opened, RevealComponentDocs)

    browser_sends(studio_user, ShowNodeDocsEvent(node_id=node))
    key = opened.entry.graph.get_node_wrapper(node).registry_key
    assert await eventually(lambda: revealed == [RevealComponentDocs(registry_key=key)])


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("mode", "enters"), [(LevelMode.VIEW, False), (LevelMode.OPERATE, True), (LevelMode.EDIT, True)]
)
async def test_entering_a_group_needs_operate(studio_user, at_mode, mode, enters) -> None:
    """The canvas asks the session's editors to enter; the editor showing the node answers."""
    opened, node = await at_mode(mode)
    asked = _listen(opened, SubgraphNavigation)

    browser_sends(studio_user, EnterGroupEvent(node_id=node))
    if enters:
        assert await eventually(lambda: bool(asked))
        assert [signal.node_id for signal in asked] == [node]
    else:
        assert await quiet(lambda: bool(asked), for_s=0.5)


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("mode", "copies"), [(LevelMode.VIEW, False), (LevelMode.OPERATE, False), (LevelMode.EDIT, True)]
)
async def test_a_copy_from_the_browser_needs_edit(studio_user, at_mode, mode, copies) -> None:
    opened, node = await at_mode(mode)
    edit_state = opened.session.context.data[EditState]

    browser_sends(studio_user, UserCopySelectedEvent(selectedNodes=[node], selectedEdges=[]))
    if copies:
        assert await eventually(lambda: edit_state.clipboard is not None)
    else:
        assert await quiet(lambda: edit_state.clipboard is not None, for_s=0.5)


@pytest.mark.anyio
@pytest.mark.parametrize("mode", _BELOW_EDIT)
async def test_a_refused_drag_puts_the_nodes_back(studio_user, at_mode, mode) -> None:
    """The browser already moved the cards; a refused drag sends them back to the model's positions."""
    opened, node = await at_mode(mode)
    sent = record_browser(studio_user)

    browser_sends(studio_user, UserDragEndEvent(nodes=[node, "gone"]))
    assert await eventually(lambda: bool(sent.of_type("syncNodePosition")))
    assert sent.of_type("syncNodePosition") == [{"nodeId": node, "position": {"x": 10.0, "y": 10.0}}], (
        "back where the node was added"
    )
    assert not opened.wrapper.state.get_errors(), "a node gone since is skipped"


@pytest.mark.anyio
@pytest.mark.parametrize("mode", _BELOW_EDIT)
async def test_a_refused_resize_puts_the_node_back(studio_user, at_mode, mode) -> None:
    opened, node = await at_mode(mode)
    sent = record_browser(studio_user)
    props = opened.entry.graph.get_node_wrapper(node).node.props

    browser_sends(
        studio_user, UserResizeEndEvent(nodeId=node, width=999.0, height=999.0, size_adapt="manual")
    )
    assert await eventually(lambda: bool(sent.of_type("syncNodeSize")))
    (size,) = sent.of_type("syncNodeSize")
    assert (size["nodeId"], size["width"], size["height"]) == (node, props.width, props.height)
    assert [moved["nodeId"] for moved in sent.of_type("syncNodePosition")] == [node]


@pytest.mark.anyio
async def test_a_refused_removal_sends_nothing_back(studio_user, at_mode) -> None:
    """Only a gesture the browser already showed is undone there; a removal waits for the server."""
    opened, node = await at_mode(LevelMode.OPERATE)
    sent = record_browser(studio_user)

    browser_sends(studio_user, UserRemoveEvent(nodes=[node], edges=[]))
    assert await quiet(lambda: bool(sent.of_type("syncNodePosition")), for_s=0.5)


_VIEW_GESTURES = {
    "edgeClicked",
    "selectionBounds",
    "selectionBoundsHide",
    "selectionChanged",
    "selectConnected",
    "canvasMounted",
    "nodesMeasured",
    "showNodeDocs",
}


@pytest.mark.anyio
async def test_the_browser_is_told_what_each_gesture_needs(studio_user, at_mode) -> None:
    """Only gestures that change nothing in the graph start at view access; selecting is one."""
    await at_mode(LevelMode.EDIT)
    needs = canvas_of(studio_user).props["gestureRequires"]

    assert {event for event, mode in needs.items() if mode == LevelMode.VIEW.value} == _VIEW_GESTURES
    assert needs[EnterGroupEvent(node_id="n").event_type] == LevelMode.OPERATE.value
    assert needs[UserRemoveEvent(nodes=[], edges=[]).event_type] == LevelMode.EDIT.value


_MENU_EVENTS = [
    ContextMenuCanvasEvent(screenX=1, screenY=2, canvasX=3, canvasY=4),
    ContextMenuEdgeEvent(screenX=1, screenY=2, canvasX=3, canvasY=4, edge_id="e"),
    ContextMenuSelectedEvent(
        screenX=1, screenY=2, canvasX=3, canvasY=4, selectedNodes=["a"], selectedEdges=[]
    ),
    ContextMenuSurfaceEvent(screenX=1, screenY=2, canvasX=3, canvasY=4, nodeId="a", surfaceId="s"),
    ContextMenuPortEvent(screenX=1, screenY=2, canvasX=3, canvasY=4, nodeId="a", portId="p"),
]


@pytest.mark.anyio
@pytest.mark.parametrize("mode", _BELOW_EDIT)
async def test_no_context_menu_opens_below_edit(studio_user, at_mode, mode) -> None:
    await at_mode(mode)

    for event in _MENU_EVENTS:
        browser_sends(studio_user, event)
    assert await quiet(lambda: bool(_open_popups(studio_user)), for_s=0.5)


@pytest.mark.anyio
async def test_a_context_menu_opens_in_edit(studio_user, at_mode) -> None:
    await at_mode(LevelMode.EDIT)

    browser_sends(studio_user, _MENU_EVENTS[0])
    assert await eventually(lambda: len(_open_popups(studio_user)) == 1)


async def _select_and_report_bounds(user: Any, node: str) -> None:
    """What the browser sends when a node is clicked: the selection, then where it sits."""
    browser_sends(user, SelectionChangedEvent(selectedNodes=[node], selectedEdges=[], activeNodeId=node))
    browser_sends(user, SelectionBoundsEvent(left=0.0, top=0.0, right=10.0, bottom=10.0))


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("mode", "shown"), [(LevelMode.VIEW, False), (LevelMode.OPERATE, False), (LevelMode.EDIT, True)]
)
async def test_the_selection_toolbar_shows_only_in_edit(studio_user, at_mode, mode, shown) -> None:
    _, node = await at_mode(mode)

    await _select_and_report_bounds(studio_user, node)
    if shown:
        assert await eventually(lambda: bool(_open_popups(studio_user)))
    else:
        assert await quiet(lambda: bool(_open_popups(studio_user)), for_s=0.5)


@pytest.mark.anyio
@pytest.mark.parametrize("mode", list(LevelMode))
async def test_a_canvas_starts_in_the_mode_of_its_level(studio_user, at_mode, mode) -> None:
    await at_mode(mode)
    assert canvas_of(studio_user).props["levelMode"] == mode.value


@pytest.mark.anyio
async def test_locking_tells_the_browser_and_closes_the_toolbar_keeping_the_selection(
    studio_user, at_mode
) -> None:
    opened, node = await at_mode(LevelMode.EDIT)
    await _select_and_report_bounds(studio_user, node)
    assert await eventually(lambda: bool(_open_popups(studio_user)))

    with studio_user:
        opened.session.publish(ToggleLock(binding_id=opened.wrapper.editor_binding_id))
    assert await eventually(lambda: canvas_of(studio_user).props["levelMode"] == LevelMode.OPERATE.value)
    assert _open_popups(studio_user) == []
    assert opened.session.context.data[EditState].selected_nodes == {node}, "selecting is looking"


@pytest.mark.anyio
async def test_locking_closes_an_open_context_menu(studio_user, at_mode) -> None:
    opened, _ = await at_mode(LevelMode.EDIT)
    browser_sends(studio_user, _MENU_EVENTS[0])
    assert await eventually(lambda: bool(_open_popups(studio_user)))

    with studio_user:
        opened.session.publish(ToggleLock(binding_id=opened.wrapper.editor_binding_id))
    assert await eventually(lambda: _open_popups(studio_user) == [])
