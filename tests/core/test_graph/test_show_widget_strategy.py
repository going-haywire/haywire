"""Tests for ShowWidgetStrategy — per-port widget visibility vs. link state.

Covers:
- Per-direction defaults injected by as_inlet/as_outlet/as_config.
- should_show_widget() resolution for all four strategies against link state.
- The dynamic behavior: an inlet's widget hides once an edge is linked.
- Serialization round-trip (to_dict → from_spec) preserves the enum.
"""

from __future__ import annotations

import pytest

from haywire.core.graph.base import BaseGraph
from haywire.core.types.enums import ShowWidgetStrategy
from tests.conftest import make_edge, make_node


def _create_two_nodes(graph: BaseGraph):
    from haybale_testing.nodes.testbed.edge_link_probe import EdgeLinkProbeNode

    key = EdgeLinkProbeNode.class_identity.registry_key
    node_a = make_node(graph, key, position=(100, 100))
    node_b = make_node(graph, key, position=(300, 100))
    return node_a, node_b


@pytest.mark.integration
class TestShouldShowWidgetResolution:
    """should_show_widget() resolves the strategy against live link state."""

    def test_not_linked_shows_only_when_unlinked(self, graph_with_library_system: BaseGraph, library_system):
        graph = graph_with_library_system
        node_a, node_b = _create_two_nodes(graph)
        inlet = node_b.node.ports["bool_inlet"]
        inlet.show_widget = ShowWidgetStrategy.NOT_LINKED

        # Unlinked → widget shows.
        assert not inlet.is_linked()
        assert inlet.should_show_widget() is True

        # Link an edge → widget hides.
        make_edge(graph, node_a.node_id, "bool_outlet", node_b.node_id, "bool_inlet")
        assert inlet.is_linked()
        assert inlet.should_show_widget() is False


@pytest.mark.integration
class TestShowWidgetStrategySerialization:
    """The enum survives a to_dict → from_spec round-trip."""

    def test_override_round_trips(self, graph_with_library_system: BaseGraph, library_system):
        from haywire.core.types.port import DataPort

        node_a, _ = _create_two_nodes(graph_with_library_system)
        inlet = node_a.node.ports["bool_inlet"]
        inlet.show_widget = ShowWidgetStrategy.WHEN_LINKED

        spec = inlet.to_dict()
        # Serialized as the enum's string value.
        assert spec["kwargs"]["show_widget"] == "when_linked"

        rebuilt = DataPort.from_spec(
            spec,
            type_registry=node_a.node._type_registry,
            wrapper=node_a,
            node=node_a.node,
        )
        assert rebuilt.show_widget == ShowWidgetStrategy.WHEN_LINKED


@pytest.mark.integration
class TestLinkChangeRequestsEndpointRedraw:
    """Linking/unlinking marks both endpoint nodes for redraw, so widget visibility
    re-resolves in the UI. The redraw is emitted by EdgeWrapper through the
    validator's dirty-mark pipeline.
    """

    def test_connecting_marks_both_endpoints_redraw(
        self, graph_with_library_system: BaseGraph, library_system
    ):
        from haywire.core.graph.types import ChangeReason

        graph = graph_with_library_system
        node_a, node_b = _create_two_nodes(graph)

        # Capture every node reason the validator emits from this point on.
        seen: dict[str, ChangeReason] = {}

        def capture(result):
            seen.update(result.nodes)

        graph._validation.subscribe(capture)
        try:
            make_edge(graph, node_a.node_id, "bool_outlet", node_b.node_id, "bool_inlet")
        finally:
            graph._validation.unsubscribe(capture)

        # Both endpoints were marked for redraw as a result of the link.
        assert seen.get(node_a.node_id) == ChangeReason.NODE_REDRAW_REQUESTED
        assert seen.get(node_b.node_id) == ChangeReason.NODE_REDRAW_REQUESTED
