"""A node's props are its only position: no second copy on the wrapper, none in the file."""

from __future__ import annotations

import pytest

from haywire.core.graph.base import BaseGraph
from haywire.core.graph.editor import Editor
from haywire.core.graph.scheduler import SyncScheduler
from haywire.core.graph.types import ChangeReason
from tests.conftest import declare_differently

pytestmark = pytest.mark.integration


def _key() -> str:
    from haybale_testing.nodes.testbed.print_probe import PrintProbeNode

    return PrintProbeNode.class_identity.registry_key


def _fresh_graph() -> BaseGraph:
    return BaseGraph(filestem="Fresh", validation_scheduler=SyncScheduler())


def _load(data: dict) -> BaseGraph:
    graph = _fresh_graph()
    graph.load_from_dict(data)
    return graph


def test_serialize_writes_no_position_key(graph_with_library_system):
    wrapper = graph_with_library_system.create_node_wrapper(_key(), position=(40.0, 60.0))
    assert "position" not in wrapper.serialize()


def test_a_position_set_through_set_property_survives_save_and_load(
    graph_with_library_system, library_system
):
    graph = graph_with_library_system
    editor = Editor(graph, library_system.get_node_factory())
    wrapper = graph.create_node_wrapper(_key(), position=(10.0, 10.0))

    assert editor.set_property(wrapper.node_id, "posX", 640.0)

    restored = _load(graph.to_dict()).node_wrappers[wrapper.node_id]
    assert restored.node.props.posX == 640.0


def _arrange(wrapper) -> None:
    """Give the node a patch position and stacking order, and a place on stage."""
    wrapper.move(640.0, 320.0)
    props = wrapper.node.props
    props.z = 7
    props.on_stage = True
    props.stage_x, props.stage_y = 30.0, 40.0
    props.stage_z = 5


def _arrangement(wrapper) -> tuple:
    props = wrapper.node.props
    return (props.get_position(), props.z, props.on_stage, props.stage_x, props.stage_y, props.stage_z)


@pytest.mark.parametrize("reason", [ChangeReason.NODE_RESET_REQUESTED, ChangeReason.NODE_HOT_RELOADED])
def test_a_rebuild_keeps_the_arrangement_only(graph_with_library_system, reason):
    graph = graph_with_library_system
    wrapper = graph.create_node_wrapper(_key(), position=(10.0, 10.0))
    _arrange(wrapper)
    default_width = wrapper.node.props.width
    default_stage_width = wrapper.node.props.stage_width
    wrapper.node.props.width = default_width + 111
    wrapper.node.props.stage_width = default_stage_width + 111

    if reason is ChangeReason.NODE_HOT_RELOADED:
        declare_differently(wrapper)
    graph._validation.mark_node_dirty(wrapper.node_id, reason)
    graph._validation.force_immediate_validation()

    assert _arrangement(wrapper) == ((640.0, 320.0), 7, True, 30.0, 40.0, 5)
    assert wrapper.node.props.width == default_width
    assert wrapper.node.props.stage_width == default_stage_width
    assert "exec" in wrapper.node.ports, "the rebuild ran init()"


def test_props_win_over_a_stale_file_position(graph_with_library_system):
    graph = graph_with_library_system
    wrapper = graph.create_node_wrapper(_key(), position=(700.0, 80.0))
    data = graph.to_dict()
    data["nodes"][wrapper.node_id]["position"] = [5, 5]

    restored = _load(data).node_wrappers[wrapper.node_id]

    assert restored.node.props.get_position() == (700.0, 80.0)


def _reset(graph, wrapper) -> None:
    graph.request_node_rebuild(wrapper.node_id)
    graph._validation.force_immediate_validation()


def test_a_rebuild_whose_construction_fails_keeps_the_position(
    graph_with_library_system, construction_fails
):
    graph = graph_with_library_system
    wrapper = graph.create_node_wrapper(_key(), position=(10.0, 10.0))
    wrapper.move(640.0, 320.0)

    construction_fails(1)
    _reset(graph, wrapper)
    assert wrapper.is_stand_in, "the rebuild's construction failed"

    _reset(graph, wrapper)

    assert wrapper.node.props.get_position() == (640.0, 320.0)


def test_a_position_given_to_a_wrapper_without_an_instance_survives_the_first_build(
    graph_with_library_system, construction_fails
):
    from haywire.core.node.node_wrapper import NodeWrapper

    graph = graph_with_library_system
    wrapper = NodeWrapper(registry_key=_key(), node_id="flaky_1", graph=graph)
    construction_fails(1)
    wrapper.build({})
    assert wrapper.is_stand_in

    wrapper.move(10.0, 20.0)
    wrapper.build({})

    assert wrapper.node.props.get_position() == (10.0, 20.0)
