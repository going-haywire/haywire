"""An ARRAY port takes its element's wire type and colour, and an array outlet on a data wire
allows several links like any data outlet.
"""

from __future__ import annotations

import pytest

from haywire.core.graph.base import BaseGraph

pytestmark = pytest.mark.integration


def _edge_link_test_node(graph: BaseGraph):
    from haybale_testing.nodes.testbed.edge_link_probe import EdgeLinkProbeNode

    key = EdgeLinkProbeNode.class_identity.registry_key
    wrapper = graph.create_node_wrapper(key, position=(100, 100))
    assert wrapper is not None
    return wrapper.node


class TestArrayTypeOutletConnectionRule:
    """An ARRAY outlet over a data element takes many links, exactly like a scalar
    data outlet; see `DataPort.takes_many_links`.
    """

    def test_two_edges_link_from_the_same_array_outlet(self, graph_with_library_system):
        """End-to-end regression: a second edge from an ARRAY outlet must
        link, not displace the first (the bug this module exists to catch).
        """
        graph = graph_with_library_system
        node_a = _edge_link_test_node(graph)
        node_b = _edge_link_test_node(graph)
        node_c = _edge_link_test_node(graph)

        edge1 = graph.create_edge_wrapper(
            node_a.wrapper.node_id, "array_float_outlet", node_b.wrapper.node_id, "pooled_array_string_inlet"
        )
        edge2 = graph.create_edge_wrapper(
            node_a.wrapper.node_id, "array_float_outlet", node_c.wrapper.node_id, "pooled_array_string_inlet"
        )

        assert edge1.state.is_valid()
        assert edge2.state.is_valid()
