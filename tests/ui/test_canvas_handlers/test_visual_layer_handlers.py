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

from haybale_graph_editor.editors.graph_canvas.event_handlers import build_event_handler_map
from haybale_graph_editor.editors.graph_canvas.handlers.visual_layer import VisualLayerHandlers
from haywire.core.graph.types import ChangeReason, ValidationResult
from haywire.core.node.layout import LayoutChannel
from haywire.ui.components.graph.event_definitions import (
    ElementRedrawEvent,
    ElementResetEvent,
    ElementRevalidateEvent,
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


def test_initial_node_panels_empty(handler):
    assert handler.node_panels == {}


def test_initial_edge_states_empty(handler):
    assert handler.edge_states == {}


# ---------------------------------------------------------------------------
# on_validated — node added
# ---------------------------------------------------------------------------


def test_on_validated_node_added_calls_add_node_visual(handler, graph):
    wrapper = MagicMock()
    _place(wrapper, 100.0, 200.0)
    graph.get_node_wrapper.return_value = wrapper

    with patch.object(handler, "add_node_visual") as mock_add:
        result = ValidationResult(
            nodes={"n1": ChangeReason.NODE_ADDED},
            edges={},
            validation_time_ms=0.0,
        )
        handler.on_validated(result)
        mock_add.assert_called_once_with(wrapper.node, (100.0, 200.0))


def test_on_validated_skips_node_add_if_panel_exists(handler, graph):
    """If node already has a panel, don't add it again."""
    handler.node_panels["n1"] = MagicMock()
    wrapper = MagicMock()
    graph.get_node_wrapper.return_value = wrapper

    with patch.object(handler, "add_node_visual") as mock_add:
        result = ValidationResult(
            nodes={"n1": ChangeReason.NODE_ADDED},
            edges={},
            validation_time_ms=0.0,
        )
        handler.on_validated(result)
        mock_add.assert_not_called()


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


def test_a_card_already_in_place_is_not_repositioned(handler, graph):
    handler.node_panels["n1"] = MagicMock(position=(100.0, 200.0))
    wrapper = MagicMock()
    _place(wrapper, 100.0, 200.0)
    graph.get_node_wrapper.return_value = wrapper

    with patch.object(handler, "update_node_position") as mock_update:
        handler.on_validated(
            ValidationResult(
                nodes={"n1": ChangeReason.NODE_VALIDATION_REQUESTED}, edges={}, validation_time_ms=0.0
            )
        )

    mock_update.assert_not_called()


def test_resync_positions_and_size_use_the_channel(graph, canvas_vue):
    handler = VisualLayerHandlers(
        graph=graph,
        route=edit_route(MagicMock()),
        skin_factory=MagicMock(),
        canvas_vue=canvas_vue,
        channel=SWAPPED,
    )
    wrapper = MagicMock()
    _place(wrapper, 10.0, 20.0)
    graph.get_node_wrapper.return_value = wrapper
    with patch.object(handler, "update_node_position") as mock_update:
        handler.resync_positions(["n1"])
    mock_update.assert_called_once_with("n1", (20.0, 10.0))

    ui_node = MagicMock()
    ui_node.wrapper.node.props = SimpleNamespace(size_adapt="manual", width=1.0, height=2.0)
    handler.node_panels["n1"] = ui_node
    handler.resync_size("n1")
    (event,), _ = canvas_vue.emit_sync_event.call_args
    assert (event.width, event.height) == (2.0, 1.0)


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


def test_on_validated_node_removed_calls_remove_node_visual(handler):
    handler.node_panels["n1"] = MagicMock()

    with patch.object(handler, "remove_node_visual") as mock_remove:
        result = ValidationResult(
            nodes={"n1": ChangeReason.NODE_REMOVED},
            edges={},
            validation_time_ms=0.0,
        )
        handler.on_validated(result)
        mock_remove.assert_called_once_with("n1")


def test_on_validated_skips_node_remove_if_no_panel(handler):
    with patch.object(handler, "remove_node_visual") as mock_remove:
        result = ValidationResult(
            nodes={"n_missing": ChangeReason.NODE_REMOVED},
            edges={},
            validation_time_ms=0.0,
        )
        handler.on_validated(result)
        mock_remove.assert_not_called()


# ---------------------------------------------------------------------------
# on_validated — edge added / removed
# ---------------------------------------------------------------------------


def test_on_validated_edge_added_registers_edge_visual(handler, graph):
    wrapper = MagicMock()
    graph.get_edge_wrapper.return_value = wrapper

    # The pass registers rather than emitting per edge: it collects payloads
    # and sends one batched SyncAllEdgesEvent at the end.
    with patch.object(handler, "_register_edge_visual") as mock_register:
        result = ValidationResult(
            nodes={},
            edges={"e1": ChangeReason.EDGE_ADDED},
            validation_time_ms=0.0,
        )
        handler.on_validated(result)
        mock_register.assert_called_once_with(wrapper)


def test_on_validated_edge_removed_calls_remove_edge_visual(handler):
    handler.edge_states["e1"] = MagicMock()

    with patch.object(handler, "remove_edge_visual") as mock_remove:
        result = ValidationResult(
            nodes={},
            edges={"e1": ChangeReason.EDGE_REMOVED},
            validation_time_ms=0.0,
        )
        handler.on_validated(result)
        mock_remove.assert_called_once_with("e1")


# ---------------------------------------------------------------------------
# on_validated — canvas resize
# ---------------------------------------------------------------------------


def test_on_validated_applies_canvas_resize(handler, canvas_vue):
    with patch.object(handler, "_apply_canvas_resize") as mock_resize:
        result = ValidationResult(
            nodes={},
            edges={},
            canvas_sizes={"patch": (1920, 1080)},
            validation_time_ms=0.0,
        )
        handler.on_validated(result)
        mock_resize.assert_called_once_with(1920, 1080)


def test_apply_canvas_resize_updates_canvas_and_zoom_container(handler, canvas_vue):
    """Canvas resize propagates to both the canvas and its zoom viewport."""
    zoom_container = MagicMock()
    canvas_vue.zoom_container = zoom_container

    handler._apply_canvas_resize(1920, 1080)

    canvas_vue.set_canvas_size.assert_called_once_with(1920, 1080)
    zoom_container.set_canvas_size.assert_called_once_with(1920, 1080)


def test_on_validated_no_resize_when_no_canvas_sizes(handler):
    with patch.object(handler, "_apply_canvas_resize") as mock_resize:
        result = ValidationResult(
            nodes={},
            edges={},
            validation_time_ms=0.0,
        )
        handler.on_validated(result)
        mock_resize.assert_not_called()


# ---------------------------------------------------------------------------
# ElementRedraw / Reset / Revalidate — graph request forwarding
# ---------------------------------------------------------------------------


def test_process_update_element_redraw_calls_graph(handler, graph):
    handler.process_update_element(ElementRedrawEvent(nodes=["n1"], edges=["e1"]))
    graph.request_node_redraw.assert_called_once_with("n1")
    graph.request_edge_redraw.assert_called_once_with("e1")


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


def test_process_update_element_revalidate_calls_graph(handler, graph):
    handler.process_update_element(ElementRevalidateEvent(nodes=[], edges=["e1"]))
    graph.request_edge_revalidation.assert_called_once_with("e1")


# ---------------------------------------------------------------------------
# Handler registration
# ---------------------------------------------------------------------------


def test_visual_layer_events_are_registered(handler):
    result = build_event_handler_map([handler])
    assert "userRemove" in result
    assert "nodeCreateRequest" in result
    assert "edgeCreated" in result
    assert "elementRedraw" in result
    assert "elementReset" in result
    assert "elementRevalidate" in result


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


def test_a_node_no_longer_in_the_graph_is_not_reported(handler, graph):
    calls: list = []
    handler.on_nodes_redrawn = calls.append
    graph.get_node_wrapper.return_value = None

    handler.on_validated(ValidationResult(nodes={"gone": ChangeReason.NODE_REDRAW_REQUESTED}))

    assert calls == []


def test_without_a_callback_a_redraw_reports_nothing(handler, graph):
    graph.get_node_wrapper.return_value = SimpleNamespace(node_id="n1")

    # Must not raise.
    handler.on_validated(ValidationResult(nodes={"n1": ChangeReason.NODE_REDRAW_REQUESTED}))
