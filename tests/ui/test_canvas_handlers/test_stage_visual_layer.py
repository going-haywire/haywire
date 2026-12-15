"""The stage canvas draws the nodes on the stage, where the stage puts them, and only the links between them.

A stage canvas mounts a card for each node on the stage, at its stage position counted from the
stage's origin, and draws an edge only when it travels on a stage wire (an annotation link) and
both its ends are on the stage. A node put on or taken off the stage comes and goes with its links.
On the stage, a connection the stage would not draw is refused with a notice.

A real graph editor (``tests/graph_editor/real_editor.py``) opens on its patch; a click on the
Stage switch mounts the stage canvas. Each gesture comes from the browser as the canvas sends it,
and the test reads the cards on each canvas and what the server sent each canvas in the browser.
"""

from __future__ import annotations

from typing import Any

import pytest

from haybale_graph_editor.editors.graph_canvas.handlers.visual_layer import STAGE_EDGE_REFUSED
from haybale_graph_editor.editors.graph_editor import CHUNKED_LOAD_THRESHOLD
from haywire.core.access import AccessTier
from haywire.core.node.layout import PATCH, STAGE
from haywire.ui.components.graph.event_definitions import (
    BaseGraphEvent,
    CanvasMountedEvent,
    EdgeCreatedEvent,
    NodeCreateRequestEvent,
    SyncAllEdgesEvent,
    SyncEdgeConnectCancelEvent,
    SyncEdgeRemovalEvent,
    SyncNodePositionEvent,
    SyncNodeSizeEvent,
    UserResizeEndEvent,
)
from tests.graph_editor.real_editor import (
    BrowserLog,
    OpenGraph,
    browser_sends,
    canvas_of,
    canvases_of,
    open_graph_editor,
    record_browser,
)
from tests.graph_editor.test_graph_editor_views import _show, _view
from tests.ui.test_canvas_handlers.large_graph import open_large_graph, when_the_bar_reaches
from tests.ui.test_canvas_handlers.test_visual_layer_auto_wire import _dragged_from
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_NOTE = "haywire-core:node:AnnotationNode"  # annotation pins on each side: top_0, right_0, bottom_0, left_0
_ADD = "haybale-testing:node:AddFloatProbeNode"  # data pins: inlets value_a, value_b; outlet result

# The graph of ``_open``, by index into ``opened.nodes``.
_NOTE_A, _NOTE_B, _NOTE_OFF, _ADD_A, _ADD_B = range(5)
_B_ON_STAGE = (10.0, 20.0)


def _staged(entry: Any) -> None:
    """Two notes and two adders on the stage, a third note off it; a link between each pair of notes."""
    wrappers = list(entry.graph.node_wrappers.values())
    for i in (_NOTE_A, _NOTE_B, _ADD_A, _ADD_B):
        wrappers[i].node.props.on_stage = True
    wrappers[_NOTE_B].node.props.stage_x, wrappers[_NOTE_B].node.props.stage_y = _B_ON_STAGE
    ids = [w.node_id for w in wrappers]
    assert entry.editor.create_edge(ids[_NOTE_A], "bottom_0", ids[_NOTE_B], "top_0")  # drawn on the stage
    assert entry.editor.create_edge(ids[_NOTE_B], "bottom_0", ids[_NOTE_OFF], "top_0")  # one end off it
    assert entry.editor.create_edge(ids[_ADD_A], "result", ids[_ADD_B], "value_a")  # a data edge


async def _open(user: Any, studio: Any) -> tuple[OpenGraph, BrowserLog]:
    """The graph of ``_staged`` on its patch, then on its stage; the browser recorded from the click."""
    opened = await open_graph_editor(user, studio, nodes=[_NOTE, _NOTE, _NOTE, _ADD, _ADD], prepare=_staged)
    opened.entry.graph.force_validation()  # the studio's tick has run since the graph was made
    log = record_browser(user)
    _show(user, "stage")
    assert await eventually(lambda: _view(canvas_of(user, opened)) == "stage")
    assert await eventually(lambda: bool(_cards(_stage(user, opened)))), "the stage has mounted its cards"
    return opened, log


def _stage(user: Any, opened: OpenGraph) -> Any:
    (stage,) = [c for c in canvases_of(user, opened) if _view(c) == "stage"]
    return stage


def _patch(user: Any, opened: OpenGraph) -> Any:
    (patch,) = [c for c in canvases_of(user, opened) if _view(c) == "patch"]
    return patch


def _cards(canvas: Any) -> dict[str, Any]:
    """The element holding each node's card on ``canvas``, by node id."""
    cards: dict[str, Any] = {}
    for el in canvas.descendants():
        if "data-node-id" in el.props:
            cards.setdefault(el.props["data-node-id"], el)  # the card comes before its pins
    return cards


def _sent(log: BrowserLog, canvas: Any, event: type[BaseGraphEvent]) -> list[dict[str, Any]]:
    """The ``data`` of each ``event`` the server sent ``canvas`` in the browser, in order."""
    return [
        e["data"]
        for name, args in log.methods_run_on(canvas)
        if name == "handleSyncEvent"
        for e in args
        if e["event_type"] == event.event_type
    ]


def _edges_sent(log: BrowserLog, canvas: Any) -> list[str]:
    return [edge["edge_id"] for batch in _sent(log, canvas, SyncAllEdgesEvent) for edge in batch["edges"]]


def _edge(opened: OpenGraph, source: int, sink: int) -> str:
    (edge,) = [
        e.edge_id
        for e in opened.entry.graph.edge_wrappers.values()
        if (e.source_node_id, e.sink_node_id) == (opened.nodes[source], opened.nodes[sink])
    ]
    return edge


def _ticked(opened: OpenGraph) -> None:
    """Run the graph's validation, as the studio's tick does; a canvas follows what it reports."""
    opened.entry.graph.force_validation()


# ---------------------------------------------------------------------------
# what the stage draws
# ---------------------------------------------------------------------------


async def test_the_stage_shows_a_card_for_each_node_on_it_and_none_for_the_rest(studio_user, studio):
    opened, _log = await _open(studio_user, studio)
    on_stage = {opened.nodes[i] for i in (_NOTE_A, _NOTE_B, _ADD_A, _ADD_B)}

    assert set(_cards(_stage(studio_user, opened))) == on_stage
    assert set(_cards(_patch(studio_user, opened))) == set(opened.nodes), "the patch shows them all"


async def test_the_stage_draws_only_a_link_between_two_nodes_on_it(studio_user, studio):
    """Not the data edge, though both its ends are on the stage, nor the link to the note off it."""
    opened, log = await _open(studio_user, studio)

    assert _edges_sent(log, _stage(studio_user, opened)) == [_edge(opened, _NOTE_A, _NOTE_B)]


async def test_a_stage_canvas_mounted_again_gets_only_the_links_it_draws(studio_user, studio):
    """A re-mounted component has lost its edges; the stage sends it back the ones it draws, no more."""
    opened, log = await _open(studio_user, studio)
    stage = _stage(studio_user, opened)
    sent = len(_sent(log, stage, SyncAllEdgesEvent))

    browser_sends(studio_user, CanvasMountedEvent(), opened)

    (again,) = _sent(log, stage, SyncAllEdgesEvent)[sent:]
    assert [edge["edge_id"] for edge in again["edges"]] == [_edge(opened, _NOTE_A, _NOTE_B)]


async def test_a_card_sits_at_its_stage_position_counted_from_the_stage_origin(studio_user, studio):
    opened, _log = await _open(studio_user, studio)

    card = _cards(_stage(studio_user, opened))[opened.nodes[_NOTE_B]]

    x, y = STAGE.to_canvas(*_B_ON_STAGE)
    assert (x, y) != _B_ON_STAGE, "the stage's origin is not the canvas's corner"
    assert (card.style["left"], card.style["top"]) == (f"{x}px", f"{y}px")


async def test_a_node_moved_on_the_stage_moves_its_stage_card_from_the_origin(studio_user, studio):
    opened, log = await _open(studio_user, studio)
    node = opened.nodes[_NOTE_A]

    assert opened.entry.editor.move_nodes_to({node: {"x": 60.0, "y": 100.0}}, STAGE)
    _ticked(opened)

    x, y = STAGE.to_canvas(60.0, 100.0)
    assert {"nodeId": node, "position": {"x": x, "y": y}} in _sent(
        log, _stage(studio_user, opened), SyncNodePositionEvent
    )


async def test_a_node_moved_far_on_the_stage_grows_the_stage_canvas_and_not_the_patch(studio_user, studio):
    opened, _log = await _open(studio_user, studio)
    stage, patch = _stage(studio_user, opened), _patch(studio_user, opened)
    patch_size = (patch.props["canvasWidth"], patch.props["canvasHeight"])

    assert opened.entry.editor.move_nodes_to({opened.nodes[_NOTE_A]: {"x": 9000.0, "y": 8000.0}}, STAGE)
    _ticked(opened)

    assert stage.props["canvasWidth"] > 9000
    assert stage.props["canvasHeight"] > 8000
    assert (patch.props["canvasWidth"], patch.props["canvasHeight"]) == patch_size


@pytest.mark.parametrize("below", [AccessTier.VIEW, AccessTier.OPERATE])
async def test_a_refused_resize_on_the_stage_puts_the_card_back_to_its_stage_size(
    studio_user, studio, tier, below
):
    """The browser already resized the card; below edit the stage sends back its size, not the patch's."""
    tier(below)
    opened = await open_graph_editor(studio_user, studio, nodes=[_ADD], prepare=_sized_on_stage)
    assert await eventually(lambda: _view(canvas_of(studio_user, opened)) == "stage")
    node = opened.nodes[0]
    log = record_browser(studio_user)

    browser_sends(
        studio_user, UserResizeEndEvent(nodeId=node, width=999.0, height=999.0, size_adapt="manual"), opened
    )

    assert await eventually(lambda: bool(_sent(log, _stage(studio_user, opened), SyncNodeSizeEvent)))
    (size,) = _sent(log, _stage(studio_user, opened), SyncNodeSizeEvent)
    assert (size["nodeId"], size["width"], size["height"]) == (node, *_STAGE_SIZE)


_STAGE_SIZE = (222.0, 111.0)


def _sized_on_stage(entry: Any) -> None:
    """One adder on the stage, opened there, its stage card sized apart from its patch card."""
    (wrapper,) = entry.graph.node_wrappers.values()
    props = wrapper.node.props
    props.on_stage = True
    setattr(props, STAGE.width, _STAGE_SIZE[0])
    setattr(props, STAGE.height, _STAGE_SIZE[1])
    assert (getattr(props, PATCH.width), getattr(props, PATCH.height)) != _STAGE_SIZE
    entry.graph.props.open_view = "stage"


# ---------------------------------------------------------------------------
# putting a node on the stage and taking it off
# ---------------------------------------------------------------------------


async def test_a_node_put_on_the_stage_comes_with_its_links(studio_user, studio):
    opened, log = await _open(studio_user, studio)
    stage = _stage(studio_user, opened)
    node = opened.nodes[_NOTE_OFF]

    assert opened.entry.editor.add_to_stage([node])
    _ticked(opened)

    assert node in _cards(stage)
    assert _edges_sent(log, stage)[-1:] == [_edge(opened, _NOTE_B, _NOTE_OFF)]


async def test_a_node_taken_off_the_stage_goes_with_its_links_and_leaves_the_rest(studio_user, studio):
    opened, log = await _open(studio_user, studio)
    stage = _stage(studio_user, opened)
    node = opened.nodes[_NOTE_A]

    assert opened.entry.editor.remove_from_stage([node])
    _ticked(opened)

    assert node not in _cards(stage)
    assert node in _cards(_patch(studio_user, opened)), "the patch still shows it"
    assert [e["edge_id"] for e in _sent(log, stage, SyncEdgeRemovalEvent)] == [
        _edge(opened, _NOTE_A, _NOTE_B)
    ]


async def test_a_node_put_on_the_stage_leaves_its_data_edges_off_it(studio_user, studio):
    opened = await open_graph_editor(studio_user, studio, nodes=[_ADD, _ADD], prepare=_one_adder_on_stage)
    _ticked(opened)
    log = record_browser(studio_user)
    _show(studio_user, "stage")
    assert await eventually(lambda: bool(_cards(_stage(studio_user, opened))))
    stage = _stage(studio_user, opened)
    node = opened.nodes[1]

    assert opened.entry.editor.add_to_stage([node])
    _ticked(opened)

    assert node in _cards(stage)
    assert _edges_sent(log, stage) == []


def _one_adder_on_stage(entry: Any) -> None:
    first, second = entry.graph.node_wrappers
    entry.graph.get_node_wrapper(first).node.props.on_stage = True
    assert entry.editor.create_edge(first, "result", second, "value_a")


# ---------------------------------------------------------------------------
# a large stage, loaded in chunks
# ---------------------------------------------------------------------------


def _a_large_stage(opened: OpenGraph) -> None:
    """Every note but the last on the stage, each linked to the next; the stage opens first."""
    for node in opened.nodes[:-1]:
        opened.entry.graph.get_node_wrapper(node).node.props.on_stage = True
    for source, sink in zip(opened.nodes, opened.nodes[1:], strict=False):
        assert opened.entry.editor.create_edge(source, "bottom_0", sink, "top_0")
    opened.entry.graph.props.open_view = "stage"


def _a_large_stage_validated(opened: OpenGraph) -> None:
    """``_a_large_stage``, validated as the studio's tick validates it before its tab is clicked.

    A graph never validated reports each node as added, which hides a stage change behind it.
    """
    _a_large_stage(opened)
    opened.entry.graph.force_validation()


async def _large_stage(user: Any, studio: Any, prepare: Any = _a_large_stage) -> Any:
    load = await open_large_graph(
        user, studio, key=_NOTE, count=CHUNKED_LOAD_THRESHOLD + 1, chained=False, prepare=prepare
    )
    load.click_its_tab()
    return load


async def test_a_large_stage_mounts_the_nodes_on_it_and_waits_for_the_links_it_draws(studio_user, studio):
    load = await _large_stage(studio_user, studio)

    await load.finished()

    assert set(load.cards()) == set(load.opened.nodes[:-1])
    (ask,) = load.asks
    assert ask.edges == CHUNKED_LOAD_THRESHOLD - 1, "the link to the note off the stage is not drawn"
    assert [len(batch) for batch in load.edge_batches()] == [ask.edges]


async def test_a_node_put_on_a_large_stage_while_it_loads_has_its_link_sent_with_the_others(
    studio_user, studio
):
    """The load sends the links once its cards are mounted: one sent before has no pins to land on."""
    load = await _large_stage(studio_user, studio, _a_large_stage_validated)
    last = load.opened.nodes[-1]

    def put_on_stage() -> None:
        assert load.opened.entry.editor.add_to_stage([last])
        load.opened.entry.graph.force_validation()
        assert last in load.cards()
        assert load.edge_batches() == [], "no link was sent mid-load"

    put = when_the_bar_reaches(load, 0.3, put_on_stage)
    await load.finished()
    await put  # its checks ran mid-load

    assert [len(batch) for batch in load.edge_batches()] == [CHUNKED_LOAD_THRESHOLD]


# ---------------------------------------------------------------------------
# connections the stage would not draw
# ---------------------------------------------------------------------------


def _connect(user: Any, opened: OpenGraph, source: int, outlet: str, sink: int, inlet: str) -> None:
    """Drop a link from ``outlet`` of node ``source`` on ``inlet`` of node ``sink``, as the browser says."""
    browser_sends(
        user,
        EdgeCreatedEvent(
            sourceNodeId=opened.nodes[source],
            outletPinId=outlet,
            sinkNodeId=opened.nodes[sink],
            inletPinId=inlet,
        ),
        opened,
    )


async def test_a_data_edge_dropped_on_the_stage_is_refused_with_a_notice(studio_user, studio):
    opened, _log = await _open(studio_user, studio)
    edges = set(opened.entry.graph.edge_wrappers)

    _connect(studio_user, opened, _ADD_A, "result", _ADD_B, "value_b")

    assert set(opened.entry.graph.edge_wrappers) == edges
    assert STAGE_EDGE_REFUSED in studio_user.notify.messages, "the user is told why"


async def test_the_same_data_edge_dropped_on_the_patch_is_made(studio_user, studio):
    opened = await open_graph_editor(
        studio_user, studio, nodes=[_NOTE, _NOTE, _NOTE, _ADD, _ADD], prepare=_staged
    )

    _connect(studio_user, opened, _ADD_A, "result", _ADD_B, "value_b")

    assert (opened.nodes[_ADD_A], opened.nodes[_ADD_B]) in {
        (e.source_node_id, e.sink_node_id)
        for e in opened.entry.graph.edge_wrappers.values()
        if e.inlet_port_id == "value_b"
    }


async def test_an_annotation_link_dropped_on_the_stage_is_made(studio_user, studio):
    opened, _log = await _open(studio_user, studio)

    _connect(studio_user, opened, _NOTE_B, "right_0", _NOTE_A, "left_0")

    assert {"right_0"} == {
        e.outlet_port_id
        for e in opened.entry.graph.edge_wrappers.values()
        if (e.source_node_id, e.sink_node_id) == (opened.nodes[_NOTE_B], opened.nodes[_NOTE_A])
    }
    assert STAGE_EDGE_REFUSED not in studio_user.notify.messages


async def test_a_node_made_on_the_stage_from_a_dragged_data_pin_is_not_wired(studio_user, studio):
    """The drag ends without an edge, and the canvas is told to drop the dragged link."""
    opened, log = await _open(studio_user, studio)
    before_nodes, before_edges = set(opened.entry.graph.node_wrappers), set(opened.entry.graph.edge_wrappers)

    browser_sends(
        studio_user,
        NodeCreateRequestEvent(
            registryKey=_ADD,
            position={"x": 400, "y": 200},
            pending_connection=_dragged_from(opened, opened.nodes[_ADD_A], "result"),
        ),
        opened,
    )

    assert set(opened.entry.graph.node_wrappers) != before_nodes, "the node was made"
    assert set(opened.entry.graph.edge_wrappers) == before_edges
    assert STAGE_EDGE_REFUSED in studio_user.notify.messages, "the user is told why"
    assert _sent(log, _stage(studio_user, opened), SyncEdgeConnectCancelEvent)
