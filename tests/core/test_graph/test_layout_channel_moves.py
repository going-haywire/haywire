"""Moves and the canvas-size check lay a node out through a layout channel.

The expected values come from the docstrings of ``LayoutChannel`` (the props fields a channel
reads and writes), ``BaseGraph.move_node`` (a move writes the channel and resizes its
canvas), ``BaseGraph.canvas_extent``, ``Editor.move_nodes_to``, ``Editor.move_nodes`` and
``MoveNodesAction.can_merge``, and from the positions each test sets.
"""

from __future__ import annotations

import pytest

from haywire.core.graph.base import _CANVAS_MIN_SIZE
from haywire.core.graph.editor import Editor
from haywire.core.node.layout import PATCH, LayoutChannel
from haywire.core.undo.actions.graph_actions import MoveNodesAction

pytestmark = pytest.mark.integration

SWAPPED = LayoutChannel(
    "swapped", x="posY", y="posX", width="height", height="width", size_adapt="size_adapt", z="z"
)


def _key() -> str:
    from haybale_testing.nodes.testbed.print_probe import PrintProbeNode

    return PrintProbeNode.class_identity.registry_key


def test_move_node_writes_the_channel_fields(graph_with_library_system):
    graph = graph_with_library_system
    wrapper = graph.create_node_wrapper(_key(), position=(1.0, 2.0))

    assert graph.move_node(wrapper.node_id, 10, 20, SWAPPED)

    assert wrapper.node.props.posY == 10
    assert wrapper.node.props.posX == 20


def test_move_nodes_to_undo_restores_the_channel_fields(graph_with_library_system, library_system):
    graph = graph_with_library_system
    editor = Editor(graph, library_system.get_node_factory())
    wrapper = graph.create_node_wrapper(_key(), position=(1.0, 2.0))

    assert editor.move_nodes_to({wrapper.node_id: {"x": 10.0, "y": 20.0}}, SWAPPED)
    assert (wrapper.node.props.posY, wrapper.node.props.posX) == (10.0, 20.0)

    assert editor.history_manager.undo()

    assert (wrapper.node.props.posX, wrapper.node.props.posY) == (1.0, 2.0)


def test_move_nodes_by_delta_uses_the_channel(graph_with_library_system, library_system):
    graph = graph_with_library_system
    editor = Editor(graph, library_system.get_node_factory())
    wrapper = graph.create_node_wrapper(_key(), position=(1.0, 2.0))

    assert editor.move_nodes([wrapper.node_id], 10.0, 20.0, SWAPPED)

    assert (wrapper.node.props.posX, wrapper.node.props.posY) == (21.0, 12.0)


def test_move_nodes_actions_do_not_merge_across_channels(graph_with_library_system):
    graph = graph_with_library_system
    wrapper = graph.create_node_wrapper(_key(), position=(1.0, 2.0))
    ids = [wrapper.node_id]

    patch_move = MoveNodesAction(graph, ids, 1.0, 1.0)
    assert patch_move.can_merge(MoveNodesAction(graph, ids, 1.0, 1.0, PATCH))
    assert not patch_move.can_merge(MoveNodesAction(graph, ids, 1.0, 1.0, SWAPPED))


def test_canvas_size_reads_the_channel(graph_with_library_system):
    graph = graph_with_library_system
    wrapper = graph.create_node_wrapper(_key(), position=(0.0, 0.0))

    # Across the swapped channel is down the patch: posY 9000, posX 0.
    assert graph.move_node(wrapper.node_id, 9000.0, 0.0, SWAPPED)
    swapped_width, swapped_height = graph.canvas_extent(SWAPPED)
    assert swapped_width > _CANVAS_MIN_SIZE
    assert swapped_height == _CANVAS_MIN_SIZE

    # The same place, moved to in the patch, measures the patch.
    assert graph.move_node(wrapper.node_id, 0.0, 9000.0, PATCH)
    assert graph.canvas_width == _CANVAS_MIN_SIZE
    assert graph.canvas_height > _CANVAS_MIN_SIZE
    assert graph.canvas_extent(SWAPPED) == (swapped_width, swapped_height)
