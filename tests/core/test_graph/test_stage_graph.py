"""The graph measures one canvas extent per channel and moves nodes on and off the stage."""

from __future__ import annotations

import pytest

from haywire.core.graph.base import _CANVAS_MIN_SIZE
from haywire.core.graph.editor import Editor
from haywire.core.graph.stage import STAGE_MARGIN, next_stage_spot
from haywire.core.graph.types import ValidationResult
from haywire.core.node.layout import STAGE

pytestmark = pytest.mark.integration


def _key() -> str:
    from haybale_testing.nodes.testbed.print_probe import PrintProbeNode

    return PrintProbeNode.class_identity.registry_key


def _editor(graph, library_system) -> Editor:
    return Editor(graph, library_system.get_node_factory())


def _collect(graph) -> list[ValidationResult]:
    """Return the list the graph's validation batches are appended to.

    The fixture graph validates synchronously, so every write is its own batch.
    """
    results: list[ValidationResult] = []
    graph._validation.subscribe(results.append)
    return results


def _node(graph, x: float = 0.0, y: float = 0.0):
    return graph.create_node_wrapper(_key(), position=(x, y))


# ---------------------------------------------------------------------------
# Extents
# ---------------------------------------------------------------------------


def test_stage_extent_measures_only_on_stage_nodes_plus_the_origin(graph_with_library_system):
    graph = graph_with_library_system
    off = _node(graph)
    on = _node(graph)
    off.node.props.stage_x = 9000.0
    off.node.props.stage_y = 9000.0
    on.node.props.on_stage = True
    on.node.props.stage_x = 2500.0

    graph._check_canvas_size(STAGE)

    width, height = graph.canvas_extent(STAGE)
    assert width > 2500 + STAGE.origin  # the on-stage node grows the width
    assert width < 9000  # the off-stage node at 9000 does not
    assert height == _CANVAS_MIN_SIZE


# ---------------------------------------------------------------------------
# NODE_STAGE_CHANGED
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# next_stage_spot
# ---------------------------------------------------------------------------


def test_next_stage_spot_stacks_by_height(graph_with_library_system):
    graph = graph_with_library_system
    spots = next_stage_spot(graph, 3, heights=[100, 50, 70])
    assert spots == [(40.0, 40.0), (40.0, 180.0), (40.0, 270.0)]


# ---------------------------------------------------------------------------
# Add / Remove from Stage
# ---------------------------------------------------------------------------


def test_add_to_stage_places_by_the_margin_rule(graph_with_library_system, library_system):
    graph = graph_with_library_system
    editor = _editor(graph, library_system)
    first = _node(graph, 0, 0)
    second = _node(graph, 0, 100)
    third = _node(graph, 0, 200)

    assert editor.add_to_stage([first.node_id])
    assert first.node.props.on_stage is True
    assert (first.node.props.stage_x, first.node.props.stage_y) == (40.0, 40.0)
    assert first.node.props.stage_size_adapt == "auto"

    assert editor.add_to_stage([second.node_id])
    expected_y = first.node.props.stage_y + first.node.props.stage_height + STAGE_MARGIN
    assert (second.node.props.stage_x, second.node.props.stage_y) == (40.0, expected_y)

    # Several at once stack in patch order, whatever order the ids arrive in.
    fourth = _node(graph, 0, 50)
    assert editor.add_to_stage([third.node_id, fourth.node_id])
    assert fourth.node.props.stage_y < third.node.props.stage_y
    assert fourth.node.props.stage_y == second.node.props.stage_y + second.node.props.stage_height + 40.0


def test_add_to_stage_skips_nodes_already_there(graph_with_library_system, library_system):
    graph = graph_with_library_system
    editor = _editor(graph, library_system)
    wrapper = _node(graph)
    assert editor.add_to_stage([wrapper.node_id])

    assert editor.add_to_stage([wrapper.node_id]) is False
    assert editor.add_to_stage(["missing"]) is False
    assert editor.remove_from_stage([]) is False

    # The refused calls recorded nothing: one undo reverts the only add.
    assert editor.history_manager.undo()
    assert wrapper.node.props.on_stage is False


def test_add_and_remove_are_one_undo_step_each(graph_with_library_system, library_system):
    graph = graph_with_library_system
    editor = _editor(graph, library_system)
    wrapper = _node(graph)
    props = wrapper.node.props
    props.stage_x = 7.0
    props.stage_y = 9.0
    props.stage_size_adapt = "manual"

    assert editor.add_to_stage([wrapper.node_id])
    assert (props.on_stage, props.stage_x, props.stage_y) == (True, 40.0, 40.0)
    assert props.stage_size_adapt == "auto"

    assert editor.history_manager.undo()
    assert props.on_stage is False
    assert (props.stage_x, props.stage_y, props.stage_size_adapt) == (7.0, 9.0, "manual")

    assert editor.history_manager.redo()
    assert (props.on_stage, props.stage_x, props.stage_y, props.stage_size_adapt) == (
        True,
        40.0,
        40.0,
        "auto",
    )

    assert editor.remove_from_stage([wrapper.node_id])
    assert props.on_stage is False
    assert editor.history_manager.undo()
    assert props.on_stage is True
    assert editor.history_manager.redo()
    assert props.on_stage is False


def test_stage_takes_annotation_edges_only(graph_with_library_system):
    from haybale_testing.nodes.testbed.add_float_probe import AddFloatProbeNode
    from haywire.barn.builtin.nodes.annotation import AnnotationNode
    from haywire.core.graph.stage import stage_takes_edge

    graph = graph_with_library_system
    a = graph.create_node_wrapper(AnnotationNode.class_identity.registry_key, position=(0, 0))
    b = graph.create_node_wrapper(AnnotationNode.class_identity.registry_key, position=(400, 0))
    x = graph.create_node_wrapper(AddFloatProbeNode.class_identity.registry_key, position=(0, 300))
    y = graph.create_node_wrapper(AddFloatProbeNode.class_identity.registry_key, position=(400, 300))
    for wrapper in (a, b, x, y):
        assert wrapper is not None

    assert stage_takes_edge(graph, a.node_id, "bottom_0", b.node_id, "top_0")
    assert not stage_takes_edge(graph, x.node_id, "result", y.node_id, "value_a")
    assert not stage_takes_edge(graph, x.node_id, "result", y.node_id, "root_in")
    assert stage_takes_edge(graph, a.node_id, "bottom_0", b.node_id, "root_in")
