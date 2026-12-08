"""Tests for VisualLayerHandlers — the pure-Python parts that don't require NiceGUI.

NiceGUI-dependent methods (add_node_visual, update_node_position, etc.) are
exercised through the integration/harness tests. Here we verify:
- Initial state
- read accessor (get_edge)
- Handler registration
- on_validated dispatch for add/remove/moved/redraw cases
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from haybale_graph_editor.editors.graph_canvas.handlers.visual_layer import VisualLayerHandlers
from haywire.core.graph.types import ChangeReason, ValidationResult
from haywire.core.node.layout import LayoutChannel
from haywire.ui.components.graph.event_definitions import (
    ElementResetEvent,
)
from tests.conftest import edit_route

pytestmark = pytest.mark.unit

SWAPPED = LayoutChannel(
    "swapped", x="posY", y="posX", width="height", height="width", size_adapt="size_adapt", z="z"
)


@pytest.fixture
def canvas_vue():
    return MagicMock()


@pytest.fixture
def graph():
    g = MagicMock()
    g.edge_wrappers = {}
    return g


@pytest.fixture
def handler(graph, canvas_vue):
    return VisualLayerHandlers(
        graph=graph,
        route=edit_route(MagicMock()),
        skin_factory=MagicMock(),
        canvas_vue=canvas_vue,
    )


# ---------------------------------------------------------------------------
# Initial state
# ---------------------------------------------------------------------------


def _place(wrapper, x: float, y: float) -> None:
    """Give a mock node a props whose ``get_position`` reads ``posX``/``posY`` like the real one."""
    props = wrapper.node.props
    props.posX, props.posY = x, y
    props.get_position.side_effect = lambda channel=None: (
        getattr(props, channel.x),
        getattr(props, channel.y),
    )


# ---------------------------------------------------------------------------
# on_validated — node added
# ---------------------------------------------------------------------------


def test_node_moved_reads_the_canvas_channel(graph, canvas_vue):
    handler = VisualLayerHandlers(
        graph=graph,
        route=edit_route(MagicMock()),
        skin_factory=MagicMock(),
        canvas_vue=canvas_vue,
        channel=SWAPPED,
    )
    handler.node_panels["n1"] = MagicMock()
    wrapper = MagicMock()
    _place(wrapper, 100.0, 200.0)
    graph.get_node_wrapper.return_value = wrapper

    with patch.object(handler, "update_node_position") as mock_update:
        handler.on_validated(
            ValidationResult(
                nodes={"n1": ChangeReason.NODE_MOVED},
                edges={},
                validation_time_ms=0.0,
            )
        )
    mock_update.assert_called_once_with("n1", (200.0, 100.0))


@pytest.mark.parametrize(
    "reason",
    [
        ChangeReason.NODE_VALIDATION_REQUESTED,
        ChangeReason.NODE_LAYOUT_CHANGED,
        ChangeReason.NODE_REDRAW_REQUESTED,
        ChangeReason.NODE_STAGE_CHANGED,
    ],
)
def test_a_move_batched_with_another_reason_still_moves_the_card(handler, graph, reason):
    """A batch keeps one reason per node; a higher or later one must not lose the move."""
    handler.node_panels["n1"] = MagicMock(position=(0.0, 0.0))
    wrapper = MagicMock()
    _place(wrapper, 100.0, 200.0)
    graph.get_node_wrapper.return_value = wrapper

    with patch.object(handler, "update_node_position") as mock_update:
        handler.on_validated(ValidationResult(nodes={"n1": reason}, edges={}, validation_time_ms=0.0))

    mock_update.assert_called_once_with("n1", (100.0, 200.0))


def test_nodes_measured_writes_the_channel_size_fields(graph, canvas_vue):
    handler = VisualLayerHandlers(
        graph=graph,
        route=edit_route(MagicMock()),
        skin_factory=MagicMock(),
        canvas_vue=canvas_vue,
        channel=SWAPPED,
    )
    props = SimpleNamespace(size_adapt="auto", width=10.0, height=10.0)
    ui_node = MagicMock()
    ui_node.wrapper.node.props = props
    handler.node_panels["n1"] = ui_node
    handler.process_nodes_measured(
        SimpleNamespace(measurements=[{"nodeId": "n1", "width": 300.0, "height": 50.0}])
    )
    assert (props.height, props.width) == (300.0, 50.0)


# ---------------------------------------------------------------------------
# on_validated — node removed
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# on_validated — edge added / removed
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# on_validated — canvas resize
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# ElementRedraw / Reset / Revalidate — graph request forwarding
# ---------------------------------------------------------------------------


def _reset_handler(graph, canvas_vue, mode):
    from haywire.core.access import LevelMode

    editor = MagicMock()
    handler = VisualLayerHandlers(
        graph=graph,
        route=edit_route(editor, getattr(LevelMode, mode)),
        skin_factory=MagicMock(),
        canvas_vue=canvas_vue,
    )
    return handler, editor


def test_a_reset_event_goes_through_the_editor(graph, canvas_vue):
    """A node Reset is one undoable step, so it is the editor's to run."""
    handler, editor = _reset_handler(graph, canvas_vue, "EDIT")

    handler.process_update_element(ElementResetEvent(nodes=["n1", "n2"], edges=["e1"]))

    editor.reset_nodes.assert_called_once_with(["n1", "n2"])
    graph.request_node_rebuild.assert_not_called()
    graph.request_edge_reset.assert_called_once_with("e1")


def test_a_reset_below_edit_does_nothing_to_nodes(graph, canvas_vue):
    handler, editor = _reset_handler(graph, canvas_vue, "VIEW")

    handler.process_update_element(ElementResetEvent(nodes=["n1"], edges=[]))

    editor.reset_nodes.assert_not_called()
    graph.request_node_rebuild.assert_not_called()


# ---------------------------------------------------------------------------
# Handler registration
# ---------------------------------------------------------------------------


def test_a_move_leaves_the_z_index_alone(handler, canvas_vue):
    """The card's z-index is its stacking order, written by the card; a move writes position only."""
    ui_node = MagicMock()
    handler.node_panels["n1"] = ui_node

    handler.update_node_position("n1", (10.0, 20.0))

    styles = [call.args[0] for call in ui_node.container.style.call_args_list if call.args]
    assert styles, "the move should restyle the container"
    assert all("z-index" not in style for style in styles)


# ---------------------------------------------------------------------------
# on_validated — redrawn nodes reported to on_nodes_redrawn
# ---------------------------------------------------------------------------


def _reported(handler, graph, result: ValidationResult) -> list:
    """Run ``on_validated`` and return each list of wrappers ``on_nodes_redrawn`` received."""
    graph.get_node_wrapper.side_effect = lambda node_id: SimpleNamespace(node_id=node_id)
    calls: list = []
    handler.on_nodes_redrawn = calls.append
    handler.on_validated(result)
    return [[w.node_id for w in wrappers] for wrappers in calls]


def test_a_redraw_request_is_reported_whether_or_not_the_canvas_draws_the_node(handler, graph):
    result = ValidationResult(nodes={"n1": ChangeReason.NODE_REDRAW_REQUESTED})

    assert _reported(handler, graph, result) == [["n1"]]


def test_a_node_a_user_edited_in_the_batch_is_not_reported(handler, graph):
    result = ValidationResult(
        nodes={"n1": ChangeReason.NODE_REDRAW_REQUESTED, "n2": ChangeReason.NODE_REDRAW_REQUESTED},
        edited_nodes=frozenset({"n1"}),
    )

    assert _reported(handler, graph, result) == [["n2"]]


@pytest.mark.parametrize(
    "reason",
    [
        ChangeReason.NODE_MOVED,
        ChangeReason.NODE_VALUE_CHANGED,
        ChangeReason.NODE_LAYOUT_CHANGED,
        ChangeReason.NODE_STAGE_CHANGED,
        ChangeReason.NODE_REMOVED,
    ],
)
def test_other_reasons_are_not_reported(handler, graph, reason):
    assert _reported(handler, graph, ValidationResult(nodes={"n1": reason})) == []
