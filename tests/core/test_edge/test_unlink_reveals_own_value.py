"""Removing an inlet's last edge shows its own value, and the node hears of it through its propagation."""

from __future__ import annotations

import pytest


@pytest.fixture
def linked_pair(graph_with_library_system, library_system):
    """Two Adds joined by an eager data edge; the sink's own value is 7.0 and the edge delivered 42.0."""
    from haybale_testing.nodes.testbed.add_float_probe import AddFloatProbeNode

    graph = graph_with_library_system
    key = AddFloatProbeNode.class_identity.registry_key
    source = graph.create_node_wrapper(key, position=(0, 0))
    sink = graph.create_node_wrapper(key, position=(300, 0))
    inlet = sink.node.ports["value_a"]
    inlet.set_value(7.0)
    edge = graph.create_edge_wrapper(source.node_id, "result", sink.node_id, "value_a")
    source.node.out("result", 42.0)
    assert inlet.get_value() == 42.0
    return graph, source, sink, edge


@pytest.mark.integration
class TestUnlinking:
    def test_the_own_value_shows_and_the_node_is_marked(self, linked_pair):
        graph, _source, sink, edge = linked_pair
        sink.node._has_dirty_ports.clear()

        graph.remove_edge_wrapper(edge.edge_id)

        assert sink.node.ports["value_a"].get_value() == 7.0
        assert "value_a" in sink.node._has_dirty_ports

    def test_an_own_write_while_linked_shows_after_unlinking(self, linked_pair):
        graph, _source, sink, edge = linked_pair
        inlet = sink.node.ports["value_a"]

        inlet.set_value(5.0)

        assert inlet.get_value() == 42.0
        graph.remove_edge_wrapper(edge.edge_id)
        assert inlet.get_value() == 5.0
