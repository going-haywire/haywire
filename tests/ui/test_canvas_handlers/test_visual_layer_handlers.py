"""A canvas follows its graph: each validation batch mounts, moves, redraws and removes what it names.

The studio's tick validates the graph and hands each canvas the batch; the canvas puts a card where
its node is, sends the browser the edges added and removed, moves a card whose node moved (even
when the batch records another reason for it), grows with the graph, and tells the session's panels
when the selected node is redrawn, unless the user edited that node in the same batch. A Redraw,
Revalidate or Reset from the canvas menu is passed on to the graph; a Reset of a node is the editor's,
as one undoable step.

A real graph editor (``tests/graph_editor/real_editor.py``) receives each change through its graph
or its editor, and each request from the browser as the canvas sends it; the test reads the cards,
what the server sent the browser, and the graph.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from haybale_graph_editor.signals import ActiveNodeRedrawn
from haywire.core.graph.types import ChangeReason, ValidationResult
from haywire.core.node.layout import PATCH, STAGE
from haywire.ui.components.graph.event_definitions import (
    BaseGraphEvent,
    ElementRedrawEvent,
    ElementResetEvent,
    ElementRevalidateEvent,
    NodeCreateRequestEvent,
    NodesMeasuredEvent,
    SelectionChangedEvent,
    SyncAllEdgesEvent,
    SyncEdgeRemovalEvent,
    SyncNodePositionEvent,
    SyncNodeRemovalEvent,
    UserResizeEndEvent,
)
from tests.graph_editor.real_editor import (
    BrowserLog,
    OpenGraph,
    browser_sends,
    canvas_of,
    open_graph_editor,
    record_browser,
)
from tests.graph_editor.test_graph_editor_views import _on_stage, _show
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_ADD = "haybale-testing:node:AddFloatProbeNode"  # inlets value_a, value_b; outlet result


def _wired(entry: Any) -> None:
    first, second = entry.graph.node_wrappers
    assert entry.editor.create_edge(first, "result", second, "value_a")


async def _open(user: Any, studio: Any, **kwargs: Any) -> tuple[OpenGraph, BrowserLog]:
    """Two adders joined by an edge, validated; the browser recorded from then on."""
    opened = await open_graph_editor(user, studio, nodes=[_ADD, _ADD], prepare=_wired, **kwargs)
    opened.entry.graph.force_validation()  # the studio's tick has run since the graph was made
    return opened, record_browser(user)


def _ticked(opened: OpenGraph) -> None:
    """Run the graph's validation, as the studio's tick does; each canvas follows the batch."""
    opened.entry.graph.force_validation()


def _cards(canvas: Any) -> dict[str, Any]:
    """The element holding each node's card on ``canvas``, by node id."""
    cards: dict[str, Any] = {}
    for el in canvas.descendants():
        if "data-node-id" in el.props:
            cards.setdefault(el.props["data-node-id"], el)  # the card comes before its pins
    return cards


def _at(card: Any) -> tuple[str, str]:
    return card.style["left"], card.style["top"]


def _sent(log: BrowserLog, event: type[BaseGraphEvent]) -> list[dict[str, Any]]:
    return log.of_type(event.event_type)


def _edges_sent(log: BrowserLog) -> list[str]:
    return [edge["edge_id"] for batch in _sent(log, SyncAllEdgesEvent) for edge in batch["edges"]]


def _edge(opened: OpenGraph) -> str:
    (edge,) = opened.entry.graph.edge_wrappers
    return edge


def _batches(opened: OpenGraph) -> list[ValidationResult]:
    """Each validation batch of the graph from now on, as the canvases receive it."""
    batches: list[ValidationResult] = []
    opened.entry.graph.subscribe_to_validation(batches.append)
    return batches


# ---------------------------------------------------------------------------
# cards and edges follow the graph
# ---------------------------------------------------------------------------


async def test_a_node_made_in_the_graph_gets_a_card_where_the_node_is(studio_user, studio):
    opened, _log = await _open(studio_user, studio)
    before = set(opened.entry.graph.node_wrappers)

    browser_sends(studio_user, NodeCreateRequestEvent(registryKey=_ADD, position={"x": 640, "y": 480}))
    _ticked(opened)

    (new,) = set(opened.entry.graph.node_wrappers) - before
    x, y = opened.entry.graph.get_node_wrapper(new).node.props.get_position(PATCH)
    assert _at(_cards(canvas_of(studio_user))[new]) == (f"{x}px", f"{y}px")


async def test_a_node_removed_from_the_graph_takes_its_card_and_edges_with_it(studio_user, studio):
    opened, log = await _open(studio_user, studio)
    node, edge = opened.nodes[0], _edge(opened)

    assert opened.entry.editor.remove_elements([node], [])
    _ticked(opened)

    assert node not in _cards(canvas_of(studio_user))
    assert [sent["nodeId"] for sent in _sent(log, SyncNodeRemovalEvent)] == [node]
    assert [sent["edge_id"] for sent in _sent(log, SyncEdgeRemovalEvent)] == [edge]


async def test_an_edge_made_in_the_graph_is_sent_to_the_browser(studio_user, studio):
    opened, log = await _open(studio_user, studio)
    first, second = opened.nodes

    assert opened.entry.editor.create_edge(first, "result", second, "value_b")
    _ticked(opened)

    (added,) = set(opened.entry.graph.edge_wrappers) - {_edge_to(opened, "value_a")}
    assert _edges_sent(log) == [added]


async def test_an_edge_removed_from_the_graph_is_taken_from_the_browser(studio_user, studio):
    opened, log = await _open(studio_user, studio)
    edge = _edge(opened)

    assert opened.entry.editor.remove_elements([], [edge])
    _ticked(opened)

    assert [sent["edge_id"] for sent in _sent(log, SyncEdgeRemovalEvent)] == [edge]


def _edge_to(opened: OpenGraph, inlet: str) -> str:
    (edge,) = [e.edge_id for e in opened.entry.graph.edge_wrappers.values() if e.inlet_port_id == inlet]
    return edge


# ---------------------------------------------------------------------------
# moves
# ---------------------------------------------------------------------------


def _redraw(opened: OpenGraph, node: str) -> None:
    opened.entry.graph.request_node_redraw(node)


def _revalidate(opened: OpenGraph, node: str) -> None:
    opened.entry.graph.request_node_revalidation(node)


def _hide_a_port(opened: OpenGraph, node: str) -> None:
    assert opened.entry.editor.set_port_hidden(node, "value_b", True)


@pytest.mark.parametrize(
    "also", [_redraw, _revalidate, _hide_a_port], ids=["redraw", "revalidate", "layout"]
)
async def test_a_node_moved_in_a_batch_that_records_another_reason_for_it_still_moves_its_card(
    studio_user, studio, also: Callable[[OpenGraph, str], None]
):
    """A batch keeps one reason per node: a move must survive a reason that outranks it."""
    opened, _log = await _open(studio_user, studio)
    node = opened.nodes[0]
    batches = _batches(opened)

    assert opened.entry.editor.move_nodes_to({node: {"x": 700.0, "y": 300.0}})
    also(opened, node)
    _ticked(opened)

    (batch,) = batches
    assert batch.nodes[node] is not ChangeReason.NODE_MOVED, "the move was outranked"
    assert _at(_cards(canvas_of(studio_user))[node]) == ("700.0px", "300.0px")


async def test_a_card_already_where_its_node_is_is_not_sent_again(studio_user, studio):
    opened, log = await _open(studio_user, studio)

    _redraw(opened, opened.nodes[0])
    _ticked(opened)

    assert _sent(log, SyncNodePositionEvent) == []


async def test_a_move_keeps_the_cards_stacking_order(studio_user, studio):
    """The card's z-index is its place in the stack, which the card writes; a move writes its position."""
    opened, _log = await _open(studio_user, studio)
    node = opened.nodes[1]
    card = _cards(canvas_of(studio_user))[node]
    stacked = card.style.get("z-index")
    assert stacked is not None, "the card is stacked"

    assert opened.entry.editor.move_nodes_to({node: {"x": 500.0, "y": 600.0}})
    _ticked(opened)

    assert _at(card) == ("500.0px", "600.0px")
    assert card.style.get("z-index") == stacked


async def test_a_node_moved_far_grows_the_canvas_and_its_viewport(studio_user, studio):
    opened, _log = await _open(studio_user, studio)
    canvas = canvas_of(studio_user)

    assert opened.entry.editor.move_nodes_to({opened.nodes[0]: {"x": 9000.0, "y": 8000.0}})
    _ticked(opened)

    size = (canvas.props["canvasWidth"], canvas.props["canvasHeight"])
    assert size[0] > 9000
    assert size[1] > 8000
    zoom = canvas.zoom_container
    assert (zoom.props["canvasWidth"], zoom.props["canvasHeight"]) == size, (
        "the viewport pans the whole canvas"
    )


# ---------------------------------------------------------------------------
# sizes measured in the browser
# ---------------------------------------------------------------------------


async def test_a_size_the_stage_measures_is_the_stage_cards_size_only(studio_user, studio):
    opened = await open_graph_editor(studio_user, studio, nodes=[_ADD], prepare=_on_stage(0))
    _show(studio_user, "stage")
    node = opened.nodes[0]
    props = opened.entry.graph.get_node_wrapper(node).node.props
    patch_size = (getattr(props, PATCH.width), getattr(props, PATCH.height))
    assert await eventually(lambda: node in _cards(canvas_of(studio_user)))

    browser_sends(
        studio_user, NodesMeasuredEvent(measurements=[{"nodeId": node, "width": 321.0, "height": 123.0}])
    )

    assert (getattr(props, STAGE.width), getattr(props, STAGE.height)) == (321.0, 123.0)
    assert (getattr(props, PATCH.width), getattr(props, PATCH.height)) == patch_size


async def _saved_graph(user: Any, studio: Any, path: Path) -> OpenGraph:
    """One adder in a graph saved to ``path``, then drawn, as a saved graph opens."""
    from haybale_haystack.states.haystack_state import HaystackState

    def save(entry: Any) -> None:
        entry.graph.force_validation()
        assert studio.session.context.app_data[HaystackState].save_graph(entry, save_as=path)

    opened = await open_graph_editor(user, studio, nodes=[_ADD], prepare=save)
    assert opened.entry.unsaved is False
    return opened


def _measured(user: Any, opened: OpenGraph, width: float, height: float) -> Any:
    """The browser measures the graph's card at ``width`` by ``height``; return the node's props."""
    (node,) = opened.nodes
    measurement = {"nodeId": node, "width": width, "height": height}
    browser_sends(user, NodesMeasuredEvent(measurements=[measurement]))
    _ticked(opened)
    props = opened.entry.graph.get_node_wrapper(node).node.props
    assert (getattr(props, PATCH.width), getattr(props, PATCH.height)) == (width, height), "the size arrived"
    return props


async def test_a_size_the_browser_measures_leaves_a_saved_graph_saved(studio_user, studio, tmp_path):
    """The first draw of a saved graph measures every card; the user changed nothing (#418)."""
    opened = await _saved_graph(studio_user, studio, tmp_path / "g.haywire")

    _measured(studio_user, opened, 256.0, 158.0)

    assert opened.entry.unsaved is False


async def test_a_size_the_browser_measures_is_no_undo_step(studio_user, studio, tmp_path):
    opened = await _saved_graph(studio_user, studio, tmp_path / "g.haywire")

    _measured(studio_user, opened, 256.0, 158.0)

    assert opened.entry.editor.can_undo() is False


async def test_the_next_save_writes_the_measured_size(studio_user, studio, tmp_path):
    from haybale_haystack.states.haystack_state import HaystackState
    from haywire.core.graph.base import BaseGraph
    from haywire.core.graph.scheduler import SyncScheduler

    path = tmp_path / "g.haywire"
    opened = await _saved_graph(studio_user, studio, path)
    _measured(studio_user, opened, 256.0, 158.0)

    assert studio.session.context.app_data[HaystackState].save_graph(opened.entry)

    reloaded = BaseGraph(validation_scheduler=SyncScheduler())
    assert reloaded.load_from_file(str(path))
    wrapper = reloaded.get_node_wrapper(opened.nodes[0])
    assert wrapper is not None
    props = wrapper.node.props
    assert (getattr(props, PATCH.width), getattr(props, PATCH.height)) == (256, 158)
    reloaded.cleanup()


async def test_a_resize_by_the_user_after_the_measurement_marks_the_graph_unsaved(
    studio_user, studio, tmp_path
):
    """A measured size counts for nothing; the same fields set by the resize gadget are an edit."""
    opened = await _saved_graph(studio_user, studio, tmp_path / "g.haywire")
    _measured(studio_user, opened, 256.0, 158.0)

    browser_sends(
        studio_user,
        UserResizeEndEvent(nodeId=opened.nodes[0], width=300.0, height=180.0, size_adapt="manual"),
    )
    _ticked(opened)

    assert opened.entry.unsaved is True


# ---------------------------------------------------------------------------
# the selected node's redraw, for the session's panels
# ---------------------------------------------------------------------------


async def test_a_redraw_of_the_selected_node_the_user_edited_in_the_same_batch_tells_the_panels_nothing(
    studio_user, studio
):
    """The user is typing in that node's panel; rebuilding the panels would take the field away."""
    opened, _log = await _open(studio_user, studio)
    node = opened.nodes[0]
    browser_sends(
        studio_user, SelectionChangedEvent(selectedNodes=[node], selectedEdges=[], activeNodeId=node)
    )
    heard: list[Any] = []
    opened.session.subscribe(ActiveNodeRedrawn, heard.append)

    assert opened.entry.editor.set_property(node, "value_b", 3.0)
    _redraw(opened, node)
    _ticked(opened)

    assert heard == []


# ---------------------------------------------------------------------------
# Redraw, Revalidate and Reset from the canvas menu
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("event", "node_reason", "edge_reason"),
    [
        (ElementRedrawEvent, ChangeReason.NODE_REDRAW_REQUESTED, ChangeReason.EDGE_REDRAW_REQUESTED),
        (
            ElementRevalidateEvent,
            ChangeReason.NODE_VALIDATION_REQUESTED,
            ChangeReason.EDGE_VALIDATION_REQUESTED,
        ),
    ],
    ids=["redraw", "revalidate"],
)
@pytest.mark.parametrize("element", ["node", "edge"])
async def test_a_request_from_the_canvas_menu_reaches_the_graph(
    studio_user, studio, event, node_reason, edge_reason, element
):
    """Asked of one element at a time: a node's revalidation names its edges too."""
    opened, _log = await _open(studio_user, studio)
    node, edge = opened.nodes[0], _edge(opened)
    batches = _batches(opened)

    browser_sends(
        studio_user,
        event(nodes=[node] if element == "node" else [], edges=[edge] if element == "edge" else []),
    )
    _ticked(opened)

    (batch,) = batches
    if element == "node":
        assert batch.nodes[node] is node_reason
    else:
        assert batch.edges[edge] is edge_reason


async def test_a_reset_from_the_canvas_menu_resets_the_edge(studio_user, studio):
    opened, _log = await _open(studio_user, studio)
    edge = _edge(opened)
    batches = _batches(opened)

    browser_sends(studio_user, ElementResetEvent(nodes=[], edges=[edge]))
    _ticked(opened)

    (batch,) = batches
    assert batch.edges[edge] is ChangeReason.EDGE_RESET_REQUESTED


async def test_a_reset_of_a_node_from_the_canvas_menu_is_one_undoable_step(studio_user, studio):
    opened, _log = await _open(studio_user, studio)
    node = opened.nodes[1]
    initial = _value_b(opened, node)
    assert opened.entry.editor.set_property(node, "value_b", initial + 7.0)
    _ticked(opened)
    opened.entry.editor.add_fence()  # the edit was an earlier gesture: steps close in time group

    browser_sends(studio_user, ElementResetEvent(nodes=[node], edges=[]))
    _ticked(opened)

    assert _value_b(opened, node) == initial
    assert opened.entry.editor.undo()
    _ticked(opened)
    assert _value_b(opened, node) == initial + 7.0, "one Undo puts the edit back"


def _value_b(opened: OpenGraph, node: str) -> Any:
    return opened.entry.graph.get_node_wrapper(node).node.ports["value_b"].data.get_own_value()
