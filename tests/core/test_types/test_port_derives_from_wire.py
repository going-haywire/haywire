"""A port's immediacy and link limits come from its wire type, never from a saved flow."""

from __future__ import annotations

import pytest

from tests.conftest import make_node

pytestmark = pytest.mark.integration


def test_a_saved_flow_is_ignored_on_load(graph_with_library_system):
    from haybale_testing.nodes.testbed.add_float_probe import AddFloatProbeNode
    from haywire.barn.builtin.wires import DataWire

    graph = graph_with_library_system
    node = make_node(graph, AddFloatProbeNode.class_identity.registry_key)
    data = graph.to_dict()
    ports = data["nodes"][node.node_id]["node_data"]["ports"]
    for spec in ports.values():
        spec["kwargs"]["flow_type"] = "callback"

    graph.clear()
    graph.load_from_dict(data)
    port = graph.node_wrappers[node.node_id].node.ports["value_a"]

    assert port.wire_type.id == DataWire.id
    assert not port.is_immediate
    # Every port, not just one: the saved flow is ignored across the whole node.
    for loaded in graph.node_wrappers[node.node_id].node.ports.values():
        assert loaded.wire_type is not None
        assert loaded.wire_type.id == DataWire.id
        assert not loaded.is_immediate


def test_a_refreshed_port_rederives_when_it_becomes_a_config_port(graph_with_library_system):
    from haybale_testing.nodes.testbed.add_float_probe import AddFloatProbeNode
    from haywire.barn.builtin.types import FLOAT

    node = make_node(graph_with_library_system, AddFloatProbeNode.class_identity.registry_key).node
    original = node.ports["value_a"]
    assert original.wire_type is not None

    with node.rejig(include=["value_a"]):
        node.add(FLOAT.as_config("value_a"))

    assert node.ports["value_a"] is original
    assert original.is_config()
    assert original.wire_type is None
    assert original.wire_key is None
