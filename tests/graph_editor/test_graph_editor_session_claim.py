"""Which pane's level the session's graph state describes, with two graph editors shown at once.

Split panes show two graph editors side by side, each the shown tab of its own slot
(``real_editor.open_side_by_side``). The session's ``active_graph`` and ``level_mode`` are what
the panels gate on, so they must describe the graph the selection lives in: the pane a pointer
goes down in claims the session, and so does a gesture on a pane's canvas; a pane the user is
not working in never does, whatever happens to its levels.

The left pane shows a plain document; the right pane shows a document holding a placement of
the macro ``Blur``, entered, so its level is locked.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, cast

import pytest

from haybale_graph_editor.states.edit_state import EditState
from haywire.core.access import LevelMode
from haywire.core.session.context import SessionContext
from haywire.core.signals import ActiveGraphMoved, GraphDataMutated, SelectionMoved, ToggleLock
from haywire.ui.components.graph.event_definitions import (
    CanvasMountedEvent,
    ContextMenuCanvasEvent,
    ContextMenuEdgeEvent,
    ContextMenuPortEvent,
    ContextMenuSelectedEvent,
    ContextMenuSurfaceEvent,
    EdgeClickedEvent,
    EdgeCreatedEvent,
    EdgeReconnectStartedEvent,
    EnterGroupEvent,
    NodesMeasuredEvent,
    SelectionBoundsEvent,
    SelectionBoundsHideEvent,
    SelectionChangedEvent,
    UserDragStartEvent,
    UserResizeEndEvent,
)
from tests.graph_editor.real_editor import (
    GraphTabs,
    OpenGraph,
    browser_sends,
    canvas_of,
    level_bar,
    open_graph_editor,
    open_side_by_side,
)
from tests.graph_editor.test_graph_editor_placement_levels import (
    _BLUR,
    _blur_with_another_node,
    _enter,
    _interior,
    _print_node,
)
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio, pytest.mark.usefixtures("macros")]

_PRINT = "haybale-testing:node:PrintProbeNode"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@dataclass
class Split:
    """Two panes of one session: the left one's slot holds a second graph, in a tab not shown."""

    left_tabs: GraphTabs
    right: OpenGraph

    @property
    def left(self) -> OpenGraph:
        return self.left_tabs.graphs[0]

    @property
    def left_other(self) -> OpenGraph:
        return self.left_tabs.graphs[1]


async def _split(user: Any, studio: Any) -> Split:
    """The right pane inside its Blur placement, then a click selecting the left pane's node.

    The session ends on the left pane, holding its node as the selection, and the pointer went
    down there last.
    """
    left_tabs, right = await open_side_by_side(user, studio, [[_PRINT], [_PRINT]], [[_BLUR]])
    split = Split(left_tabs=left_tabs, right=right.graphs[0])
    _enter(user, split.right.nodes[0], split.right)
    _pointer_down(user, split.left)
    _select(user, split.left, split.left.nodes[0])
    return split


def _pointer_down(user: Any, opened: OpenGraph, binding_id: str | None = None) -> None:
    """Press the pointer in ``opened``'s editor (or in the editor bound to ``binding_id``).

    The browser reports the editor under the pointer, which the shell writes to the session's
    key target; the browser is outside the process (CS-V3), so the test writes it.
    """
    with user:
        opened.session.context.target_binding_id = binding_id or opened.wrapper.editor_binding_id


def _select(user: Any, opened: OpenGraph, node: str) -> None:
    event = SelectionChangedEvent(selectedNodes=[node], selectedEdges=[], activeNodeId=node)
    browser_sends(user, event, opened)


def _edit(opened: OpenGraph) -> Any:
    return opened.session.context.data[EditState]


def _mode(opened: OpenGraph) -> LevelMode:
    return opened.session.context.level_mode


def _listen(opened: OpenGraph, signal_type: Any) -> list[Any]:
    heard: list[Any] = []
    opened.session.subscribe(signal_type, heard.append)
    return heard


def _selection(opened: OpenGraph) -> tuple[set[str], str | None]:
    """The session's selected nodes and the id of its active node."""
    edit = _edit(opened)
    return set(edit.selected_nodes), edit.active_node.node_id if edit.active_node is not None else None


def _interior_node(split: Split) -> str:
    """The node inside the right pane's placement, as it is now."""
    return _print_node(_interior(split.right))


# ---------------------------------------------------------------------------
# the pane the pointer goes down in
# ---------------------------------------------------------------------------


async def test_a_pointer_down_in_the_other_pane_moves_the_session_to_its_level(studio_user, studio) -> None:
    split = await _split(studio_user, studio)

    _pointer_down(studio_user, split.right)

    assert _edit(split.right).active_graph is _interior(split.right)
    assert _mode(split.right) is LevelMode.OPERATE
    assert _selection(split.right) == (set(), None)


async def test_the_selection_the_click_makes_after_its_pointer_down_stays(studio_user, studio) -> None:
    """The pointer-down arrives before the canvas's events of the same click."""
    split = await _split(studio_user, studio)
    inside = _interior_node(split)

    _pointer_down(studio_user, split.right)
    _select(studio_user, split.right, inside)

    assert _edit(split.right).active_graph is _interior(split.right)
    assert _selection(split.right) == ({inside}, inside)


async def test_a_pointer_down_back_in_the_first_pane_drops_the_other_panes_selection(
    studio_user, studio
) -> None:
    """The selection names nodes of the graph left behind."""
    split = await _split(studio_user, studio)
    _pointer_down(studio_user, split.right)
    _select(studio_user, split.right, _interior_node(split))

    _pointer_down(studio_user, split.left)

    assert _edit(split.left).active_graph is split.left.entry.graph
    assert _mode(split.left) is LevelMode.EDIT
    assert _selection(split.left) == (set(), None)


async def test_a_pointer_down_in_an_editor_that_is_no_graph_moves_nothing(studio_user, studio) -> None:
    split = await _split(studio_user, studio)
    moved = _listen(split.left, ActiveGraphMoved)
    left_node = split.left.nodes[0]

    _pointer_down(studio_user, split.left, "studio:editors:Shortcuts")

    assert _edit(split.left).active_graph is split.left.entry.graph
    assert _selection(split.left) == ({left_node}, left_node)
    assert moved == []


# ---------------------------------------------------------------------------
# a pane the user is not working in
# ---------------------------------------------------------------------------


async def test_a_save_of_the_macro_open_in_the_other_pane_leaves_the_session(
    studio_user, studio, macros
) -> None:
    split = await _split(studio_user, studio)
    old = canvas_of(studio_user, split.right)
    moved = _listen(split.left, SelectionMoved)
    heard = _listen(split.right, GraphDataMutated)

    macros.save("Blur", _blur_with_another_node())
    assert await eventually(lambda: heard and canvas_of(studio_user, split.right) is not old)

    left_node = split.left.nodes[0]
    assert _edit(split.left).active_graph is split.left.entry.graph
    assert _mode(split.left) is LevelMode.EDIT
    assert _selection(split.left) == ({left_node}, left_node)
    assert moved == []


async def test_the_other_pane_claims_the_new_interior_once_the_pointer_goes_there(
    studio_user, studio, macros
) -> None:
    split = await _split(studio_user, studio)
    old = canvas_of(studio_user, split.right)
    heard = _listen(split.right, GraphDataMutated)
    macros.save("Blur", _blur_with_another_node())
    assert await eventually(lambda: heard and canvas_of(studio_user, split.right) is not old)

    _pointer_down(studio_user, split.right)

    assert _edit(split.right).active_graph is _interior(split.right)
    assert _mode(split.right) is LevelMode.OPERATE


async def test_the_pane_holding_the_session_follows_the_save(studio_user, studio, macros) -> None:
    split = await _split(studio_user, studio)
    _pointer_down(studio_user, split.right)
    old = _interior(split.right)
    heard = _listen(split.right, GraphDataMutated)

    macros.save("Blur", _blur_with_another_node())
    assert await eventually(lambda: heard and _interior(split.right) is not old)

    assert _edit(split.right).active_graph is _interior(split.right)
    assert _mode(split.right) is LevelMode.OPERATE


async def test_a_level_of_the_other_pane_closing_leaves_the_session(studio_user, studio) -> None:
    """Its placement deleted, as another window on the same document deletes it."""
    split = await _split(studio_user, studio)
    moved = _listen(split.left, SelectionMoved)
    heard = _listen(split.right, GraphDataMutated)

    with studio_user:
        split.right.entry.editor.remove_elements([split.right.nodes[0]], [])
    assert await eventually(lambda: heard and level_bar(studio_user, split.right).tabs == [])

    left_node = split.left.nodes[0]
    assert _edit(split.left).active_graph is split.left.entry.graph
    assert _selection(split.left) == ({left_node}, left_node)
    assert moved == []


# ---------------------------------------------------------------------------
# a gesture on a canvas, whatever the key target says
# ---------------------------------------------------------------------------


async def _target_left_on_the_right(user: Any, studio: Any) -> Split:
    """The pointer last went down in the right pane, then a tab click in the left pane took the session.

    A slot's tab bar is no editor, so the key target stays on the right pane: a further click
    there moves no target, and only the canvas's own gesture can claim the session.
    """
    split = await _split(user, studio)
    _pointer_down(user, split.right)
    split.left_tabs.focus(user, split.left_other)
    assert _edit(split.right).active_graph is split.left_other.entry.graph
    return split


async def test_a_click_on_the_other_panes_canvas_claims_its_level_and_selects_there(
    studio_user, studio
) -> None:
    split = await _target_left_on_the_right(studio_user, studio)
    inside = _interior_node(split)

    _select(studio_user, split.right, inside)

    assert _edit(split.right).active_graph is _interior(split.right)
    assert _mode(split.right) is LevelMode.OPERATE
    assert _selection(split.right) == ({inside}, inside)


_AT: dict[str, Any] = {"screenX": 1, "screenY": 2, "canvasX": 3, "canvasY": 4}
_GESTURES = {
    "canvas menu": lambda node: ContextMenuCanvasEvent(**_AT),
    "edge menu": lambda node: ContextMenuEdgeEvent(**_AT, edge_id="nowhere"),
    "selection menu": lambda node: ContextMenuSelectedEvent(**_AT, selectedNodes=[node], selectedEdges=[]),
    "surface menu": lambda node: ContextMenuSurfaceEvent(**_AT, nodeId=node, surfaceId="s"),
    "port menu": lambda node: ContextMenuPortEvent(**_AT, nodeId=node, portId="p"),
    "edge click": lambda node: EdgeClickedEvent(edge_id="nowhere"),
    "edge reconnect": lambda node: EdgeReconnectStartedEvent(edge_id="nowhere"),
    "edge drawn": lambda node: EdgeCreatedEvent(
        sourceNodeId=node, outletPinId="out", sinkNodeId=node, inletPinId="in"
    ),
    "drag": lambda node: UserDragStartEvent(nodes=[node]),
    "resize": lambda node: UserResizeEndEvent(nodeId=node, width=10.0, height=10.0, size_adapt="fixed"),
    "double click": lambda node: EnterGroupEvent(node_id=node),
}


@pytest.mark.parametrize("gesture", list(_GESTURES))
async def test_a_pointer_gesture_on_the_other_panes_canvas_claims_its_level(
    studio_user, studio, gesture
) -> None:
    """What the gesture asks for is asked of the graph it was made on: the session describes that one first.

    Refused or not: the right pane's level is locked, so most of these change nothing there. A
    click's selection is the test above.
    """
    split = await _target_left_on_the_right(studio_user, studio)

    browser_sends(studio_user, _GESTURES[gesture](_interior_node(split)), split.right)

    assert _edit(split.right).active_graph is _interior(split.right)
    assert _mode(split.right) is LevelMode.OPERATE


_ON_ITS_OWN = [
    CanvasMountedEvent(),
    NodesMeasuredEvent(measurements=[]),
    SelectionBoundsEvent(left=0.0, top=0.0, right=10.0, bottom=10.0),
    SelectionBoundsHideEvent(),
]


@pytest.mark.parametrize("event", _ON_ITS_OWN, ids=lambda e: e.event_type)
async def test_an_event_a_canvas_sends_on_its_own_claims_nothing(studio_user, studio, event) -> None:
    """The browser sends these after a mount, a measure or a pan: no user is pointing there."""
    split = await _target_left_on_the_right(studio_user, studio)
    moved = _listen(split.left_other, ActiveGraphMoved)

    browser_sends(studio_user, event, split.right)

    assert _edit(split.right).active_graph is split.left_other.entry.graph
    assert moved == []


async def test_a_gesture_on_the_canvas_holding_the_session_tells_no_move(studio_user, studio) -> None:
    opened = await open_graph_editor(studio_user, studio, nodes=[_PRINT])
    moved = _listen(opened, ActiveGraphMoved)

    _select(studio_user, opened, opened.nodes[0])

    assert moved == []


# ---------------------------------------------------------------------------
# a redraw
# ---------------------------------------------------------------------------


async def test_a_redraw_of_the_other_pane_keeps_this_panes_selection(studio_user, studio) -> None:
    split = await _split(studio_user, studio)
    moved = _listen(split.left, SelectionMoved)

    with studio_user:
        split.right.wrapper.redraw()

    left_node = split.left.nodes[0]
    assert _edit(split.left).active_graph is split.left.entry.graph
    assert _selection(split.left) == ({left_node}, left_node)
    assert moved == []


async def test_a_redraw_of_the_pane_holding_the_session_drops_its_selection(studio_user, studio) -> None:
    """The rebuilt canvases select nothing, so neither does the session."""
    split = await _split(studio_user, studio)

    with studio_user:
        split.left.wrapper.redraw()

    assert _selection(split.left) == (set(), None)


# ---------------------------------------------------------------------------
# the lock
# ---------------------------------------------------------------------------


async def test_a_lock_toggle_tells_the_session_level_mode_once(studio_user, studio) -> None:
    """The panels that gate on the mode subscribe to the session's ``level_mode``."""
    opened = await open_graph_editor(studio_user, studio)
    told = _listen(opened, cast(Any, SessionContext.level_mode))

    with studio_user:
        opened.session.publish(ToggleLock(binding_id=opened.wrapper.editor_binding_id))

    assert _mode(opened) is LevelMode.OPERATE
    assert len(told) == 1
