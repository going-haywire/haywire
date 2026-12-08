"""Integration tests for edge connections using EdgeLinkProbeNode.

Tests connection behaviors between different port types:
- Data inlet many-to-one (replacement) and many-to-many (pooled)
- Adapter chain creation for different type combinations
- Execute flow connection rules (one outgoing connection)
- Cross flow-type connection rejection (exec/data/callback isolation)
- Derived type connections (TEST_TEMPERATURE → TEST_FLOAT)
- Array type adapter chains
"""

from __future__ import annotations

import pytest

from haywire.core.edge.edge_wrapper import EdgeWrapper
from haywire.core.graph.base import BaseGraph
from haywire.core.node.node_wrapper import NodeWrapper
from haywire.core.types import Propagation


def _make_node(graph: BaseGraph, position: tuple[float, float]) -> NodeWrapper:
    """Create one EdgeLinkProbeNode, failing loudly if the factory returns None.

    ``create_node_wrapper`` is Optional-returning; every test here treats a
    failed creation as a broken precondition rather than a scenario, so narrow
    it once with a clear message instead of dereferencing None downstream.
    """
    from haybale_testing.nodes.testbed.edge_link_probe import EdgeLinkProbeNode

    wrapper = graph.create_node_wrapper(EdgeLinkProbeNode.class_identity.registry_key, position=position)
    assert wrapper is not None, f"node creation failed at {position}"
    return wrapper


def _link(
    graph: BaseGraph,
    source: NodeWrapper,
    outlet: str,
    sink: NodeWrapper,
    inlet: str,
    lazy: bool = False,
) -> EdgeWrapper:
    """Create an edge, asserting the wrapper exists.

    A None here means the graph refused to build an edge at all — distinct from
    building an *invalid* edge, which the tests assert on via ``edge.state``.
    """
    edge = graph.create_edge_wrapper(
        source.node_id,
        outlet,
        sink.node_id,
        inlet,
        propagation=Propagation.LAZY if lazy else Propagation.EAGER,
    )
    assert edge is not None, f"edge creation failed: {outlet} -> {inlet}"
    return edge


@pytest.mark.integration
class TestEdges:
    """Test edge connection behaviors using EdgeLinkProbeNode."""

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _create_two_nodes(self, graph: BaseGraph) -> tuple[NodeWrapper, NodeWrapper]:
        """Create two EdgeLinkProbeNode instances and return their wrappers."""
        return _make_node(graph, (100, 100)), _make_node(graph, (300, 100))

    def _create_three_nodes(self, graph: BaseGraph) -> tuple[NodeWrapper, NodeWrapper, NodeWrapper]:
        """Create three EdgeLinkProbeNode instances and return their wrappers."""
        return (
            _make_node(graph, (100, 100)),
            _make_node(graph, (300, 100)),
            _make_node(graph, (500, 100)),
        )

    def _get_port(self, node_wrapper: NodeWrapper, port_id: str):
        """Get a DataPort by id from a node wrapper."""
        return node_wrapper.node.ports[port_id]

    # ==================================================================
    # DATA INLET: Many-to-One (single-connection replacement)
    # ==================================================================

    def test_data_inlet_second_valid_edge_replaces_first(
        self, graph_with_library_system: BaseGraph, library_system
    ):
        """When a second valid connection targets a single-connection inlet,
        it should replace the first connection. The first edge should
        become unlinked on the inlet side.
        """
        graph = graph_with_library_system
        node_a, node_b, node_c = self._create_three_nodes(graph)

        edge_1 = _link(graph, node_a, "bool_outlet", node_c, "bool_inlet")
        edge_2 = _link(graph, node_b, "bool_outlet", node_c, "bool_inlet")

        assert edge_1 is not None
        assert edge_2 is not None

        inlet_port = self._get_port(node_c, "bool_inlet")

        # Inlet should only have one linked edge — the second one
        assert len(inlet_port.incoming.linked) == 1
        assert edge_2.edge_id in inlet_port.incoming.linked

        # The second edge should not be valid
        assert not edge_1.state.is_valid()

        # The second edge should be valid
        assert edge_2.state.is_valid()

        # The first edge should no longer be linked on the inlet side
        assert not edge_1.state.is_inlet_linked

    def test_data_inlet_second_invalid_edge_does_not_replace_first(
        self, graph_with_library_system: BaseGraph, library_system
    ):
        """When a second connection to an inlet is invalid (e.g. cross flow-type),
        it should NOT displace the first valid connection.
        Only valid connections should cause replacement.
        """
        graph = graph_with_library_system
        node_a, node_b, node_c = self._create_three_nodes(graph)

        # First: a valid bool→bool connection
        edge_valid = _link(graph, node_a, "bool_outlet", node_c, "bool_inlet")
        assert edge_valid is not None
        assert edge_valid.state.is_valid()

        # Second: try to connect exec outlet → data inlet (cross flow-type)
        edge_invalid = _link(graph, node_b, "execute_out", node_c, "bool_inlet")

        # The invalid edge should not be functional
        assert not edge_invalid.state.is_functional()

        inlet_port = self._get_port(node_c, "bool_inlet")
        # The first valid edge should still be linked
        assert edge_valid.edge_id in inlet_port.incoming.linked
        assert edge_valid.state.is_inlet_linked

        assert edge_valid.state.is_valid()
        assert not edge_invalid.state.is_valid()

    # ==================================================================
    # DATA INLET: Many-to-Many (Pooled Inlets)
    # ==================================================================

    def test_pooled_inlet_accepts_multiple_edges(self, graph_with_library_system: BaseGraph, library_system):
        """Pooled inlets should accept multiple connections simultaneously."""
        graph = graph_with_library_system
        node_a, node_b, node_c = self._create_three_nodes(graph)

        edge_1 = _link(graph, node_a, "bool_outlet", node_c, "pooled_bool_inlet")
        edge_2 = _link(graph, node_b, "bool_outlet", node_c, "pooled_bool_inlet")

        assert edge_1 is not None
        assert edge_2 is not None
        assert edge_1.state.is_valid()
        assert edge_2.state.is_valid()

        pooled_port = self._get_port(node_c, "pooled_bool_inlet")
        assert pooled_port.takes_many_links is True
        assert len(pooled_port.incoming.linked) == 2

    def test_data_outlet_allows_multiple_edges(self, graph_with_library_system: BaseGraph, library_system):
        """Data outlets should allow multiple outgoing connections."""
        graph = graph_with_library_system
        node_a, node_b, node_c = self._create_three_nodes(graph)

        edge_1 = _link(graph, node_a, "bool_outlet", node_b, "bool_inlet")
        edge_2 = _link(graph, node_a, "bool_outlet", node_c, "bool_inlet")

        assert edge_1.state.is_valid()
        assert edge_2.state.is_valid()

        outlet_port = self._get_port(node_a, "bool_outlet")
        assert outlet_port.takes_many_links is True
        assert len(outlet_port.outgoing.linked) == 2

    # ==================================================================
    # ADAPTER CHAIN CREATION
    # ==================================================================

    def test_array_different_element_type_has_adapter(
        self, graph_with_library_system: BaseGraph, library_system
    ):
        """ARRAY[TEST_BOOL] outlet → pooled ARRAY[TEST_STRING] inlet should
        require an ArrayArrayAdapter wrapping a scalar chain.

        Since pooled_array_string_inlet stores ARRAY[TEST_STRING],
        and the outlet is ARRAY[TEST_BOOL], adapter chain should have
        the ArrayArrayAdapter + element adapters.
        """
        graph = graph_with_library_system
        node_a, node_b = self._create_two_nodes(graph)

        edge = _link(graph, node_a, "array_bool_outlet", node_b, "pooled_array_string_inlet")

        assert edge.state.is_valid()
        # Should have adapter(s) for element conversion
        assert len(edge.edge.chain_adapter_keys) == 4

    # ==================================================================
    # DERIVED TYPE CONNECTIONS (TEST_TEMPERATURE extends TEST_FLOAT)
    # ==================================================================

    def test_derived_type_to_parent_type_no_adapter(
        self, graph_with_library_system: BaseGraph, library_system
    ):
        """TEST_TEMPERATURE (derived from TEST_FLOAT) → TEST_FLOAT inlet
        should work without any adapters (child → parent passthrough).
        """
        graph = graph_with_library_system
        node_a, node_b = self._create_two_nodes(graph)

        edge = _link(graph, node_a, "temperature_outlet", node_b, "float_inlet")

        assert edge.state.is_valid()
        assert len(edge.edge.chain_adapter_keys) == 0

    def test_parent_type_to_derived_type_rejected(
        self, graph_with_library_system: BaseGraph, library_system
    ):
        """TEST_FLOAT → TEST_TEMPERATURE inlet should fail because
        parent → child is a narrowing conversion. Not every float
        is a valid temperature. An explicit adapter would be required.
        """
        graph = graph_with_library_system
        node_a, node_b = self._create_two_nodes(graph)

        edge = _link(graph, node_a, "float_outlet", node_b, "temperature_inlet")

        assert not edge.state.is_built
        assert edge.state.error_build is not None

    # ==================================================================
    # EXECUTE FLOW CONNECTIONS (CONTROL type)
    # ==================================================================

    def test_exec_outlet_single_edge_only(self, graph_with_library_system: BaseGraph, library_system):
        """EXEC outlets should only allow one outgoing connection.
        A second connection should replace the first.
        """
        graph = graph_with_library_system
        node_a, node_b, node_c = self._create_three_nodes(graph)

        edge_1 = _link(graph, node_a, "execute_out", node_b, "execute_inlet")
        edge_2 = _link(graph, node_a, "execute_out", node_c, "execute_inlet")

        outlet_port = self._get_port(node_a, "execute_out")
        assert outlet_port.takes_many_links is False
        assert len(outlet_port.outgoing.linked) == 1

        # The second edge should be the one linked
        assert edge_2.edge_id in outlet_port.outgoing.linked
        # The first edge should no longer be linked on the outlet side
        assert not edge_1.state.is_outlet_linked

        assert not edge_1.state.is_valid()
        assert edge_2.state.is_valid()

    # ==================================================================
    # CALLBACK FLOW CONNECTIONS
    # ==================================================================

    # Note: formal validation checks type compatibility and flow type rules,
    # but the edge may not be fully "valid" until built, especially for
    # callbacks outlets can only be attached to event nodes

    # ==================================================================
    # CROSS FLOW-TYPE CONNECTION REJECTION
    # ==================================================================

    def test_exec_to_data_inlet_rejected(self, graph_with_library_system: BaseGraph, library_system):
        """EXEC outlet → DATA inlet should be rejected (flow type mismatch)."""
        graph = graph_with_library_system
        node_a, node_b = self._create_two_nodes(graph)

        edge = _link(graph, node_a, "execute_out", node_b, "bool_inlet")

        assert not edge.state.is_formally_validated
        assert edge.state.error_formal is not None

        assert not edge.state.is_valid()

    # ==================================================================
    # DIRECTION VALIDATION (outlet-to-outlet, inlet-to-inlet)
    # ==================================================================

    def test_outlet_to_outlet_rejected(self, graph_with_library_system: BaseGraph, library_system):
        """Connecting outlet → outlet should be rejected."""
        graph = graph_with_library_system
        node_a, node_b = self._create_two_nodes(graph)

        edge = _link(graph, node_a, "bool_outlet", node_b, "bool_outlet")

        assert not edge.state.is_formally_validated
        assert edge.state.error_formal is not None

        assert not edge.state.is_valid()

    # ==================================================================
    # SELF-CONNECTION
    # ==================================================================

    # ==================================================================
    # EDGE REMOVAL
    # ==================================================================

    def test_remove_edge_unlinks_ports(self, graph_with_library_system: BaseGraph, library_system):
        """Removing an edge should unlink it from both ports."""
        graph = graph_with_library_system
        node_a, node_b = self._create_two_nodes(graph)

        edge = _link(graph, node_a, "bool_outlet", node_b, "bool_inlet")
        assert edge.state.is_valid()

        outlet_port = self._get_port(node_a, "bool_outlet")
        inlet_port = self._get_port(node_b, "bool_inlet")

        assert outlet_port.is_linked()
        assert inlet_port.is_linked()

        graph.remove_edge_wrapper(edge.edge_id)

        assert not outlet_port.is_linked()
        assert not inlet_port.is_linked()

    # ==================================================================
    # EDGE STATE INSPECTION
    # ==================================================================

    # ==================================================================
    # INCOMPATIBLE SCALAR-TO-COMPOUND CONNECTIONS
    # ==================================================================

    def test_scalar_to_array_inlet_rejected(self, graph_with_library_system: BaseGraph, library_system):
        """A scalar outlet (TEST_BOOL) to an array-typed pooled inlet
        (Pooled ARRAY[TEST_STRING]) should fail since scalar ↔ compound
        is not supported.
        """
        graph = graph_with_library_system
        node_a, node_b = self._create_two_nodes(graph)

        edge = _link(graph, node_a, "bool_outlet", node_b, "pooled_array_string_inlet")

        assert not edge.state.is_built
        assert not edge.state.is_valid()

    # ==================================================================
    # MULTIPLE ADAPTER CHAIN VERIFICATION
    # ==================================================================

    # ==================================================================
    # POOLED PORT CONFIGURATION
    # ==================================================================

    # ==================================================================
    # TWO-TIER PORT STORAGE & RE-ENABLEMENT
    # ==================================================================

    def test_displaced_edge_remains_in_all_edges(self, graph_with_library_system: BaseGraph, library_system):
        """When a second valid edge displaces the first on a single-connection
        inlet, the displaced edge should leave _linked_edges but remain
        tracked in _all_edges.
        """
        graph = graph_with_library_system
        node_a, node_b, node_c = self._create_three_nodes(graph)

        edge_1 = _link(graph, node_a, "bool_outlet", node_c, "bool_inlet")
        edge_2 = _link(graph, node_b, "bool_outlet", node_c, "bool_inlet")

        inlet_port = self._get_port(node_c, "bool_inlet")

        # Displaced edge leaves _linked_edges
        assert edge_1.edge_id not in inlet_port.incoming.linked
        # But remains in _all_edges
        assert edge_1.edge_id in inlet_port.incoming.all
        # Active edge is in both
        assert edge_2.edge_id in inlet_port.incoming.linked
        assert edge_2.edge_id in inlet_port.incoming.all

    def test_reenable_after_active_edge_removed(self, graph_with_library_system: BaseGraph, library_system):
        """When the active edge on a single-connection inlet is removed,
        a previously displaced but functional edge should be automatically
        re-enabled (promoted back to _linked_edges).
        """
        graph = graph_with_library_system
        node_a, node_b, node_c = self._create_three_nodes(graph)

        edge_1 = _link(graph, node_a, "bool_outlet", node_c, "bool_inlet")
        edge_2 = _link(graph, node_b, "bool_outlet", node_c, "bool_inlet")

        # edge_1 is displaced, edge_2 is active
        assert not edge_1.state.is_linked
        assert edge_2.state.is_linked

        # Remove the active edge
        graph.remove_edge_wrapper(edge_2.edge_id)

        inlet_port = self._get_port(node_c, "bool_inlet")

        # edge_1 should be re-enabled
        assert edge_1.edge_id in inlet_port.incoming.linked
        assert edge_1.state.is_linked
        assert edge_1.state.is_inlet_linked
        assert edge_1.state.is_outlet_linked
        assert edge_1.state.error_link is None

    def test_asymmetric_inlet_displacement(self, graph_with_library_system: BaseGraph, library_system):
        """When an edge is displaced from an INLET, the source outlet
        MUST be informed (the outlet removes the edge from its linked set
        so pipes are rebuilt correctly).
        """
        graph = graph_with_library_system
        node_a, node_b, node_c = self._create_three_nodes(graph)

        edge_1 = _link(graph, node_a, "bool_outlet", node_c, "bool_inlet")
        assert edge_1.state.is_valid()

        # Displace edge_1 at the inlet
        _link(graph, node_b, "bool_outlet", node_c, "bool_inlet")

        outlet_port_a = self._get_port(node_a, "bool_outlet")

        # edge_1 should be removed from the source outlet's linked set
        assert edge_1.edge_id not in outlet_port_a.outgoing.linked
        # edge_1 should not be linked on either side
        assert not edge_1.state.is_inlet_linked
        assert not edge_1.state.is_outlet_linked
        assert not edge_1.state.is_linked

    def test_asymmetric_outlet_displacement(self, graph_with_library_system: BaseGraph, library_system):
        """When an edge is displaced from an OUTLET (e.g. exec outlet,
        single-connection), the sink inlet should NOT be informed.
        The inlet retains the stale edge in its linked set.
        """
        graph = graph_with_library_system
        node_a, node_b, node_c = self._create_three_nodes(graph)

        # Exec outlets are single-connection
        edge_1 = _link(graph, node_a, "execute_out", node_b, "execute_inlet")
        assert edge_1.state.is_valid()

        # Displace edge_1 at the outlet
        _link(graph, node_a, "execute_out", node_c, "execute_inlet")

        outlet_port_a = self._get_port(node_a, "execute_out")
        inlet_port_b = self._get_port(node_b, "execute_inlet")

        # edge_1 should be removed from outlet
        assert edge_1.edge_id not in outlet_port_a.outgoing.linked
        # Sink inlet NOT informed — edge_1 remains in inlet's linked set
        assert edge_1.edge_id in inlet_port_b.incoming.linked

        # Edge state reflects asymmetry
        assert edge_1.state.is_inlet_linked  # Stale but harmless
        assert not edge_1.state.is_outlet_linked
        assert not edge_1.state.is_linked

    # ==================================================================
    # VALIDATION PIPELINE: HOT RELOAD & RECONFIGURATION
    # ==================================================================

    def _create_dynamic_node(self, graph: BaseGraph):
        """Create a DynamicPortProbeNode and return its wrapper."""
        from haybale_testing.nodes.testbed.dynamic_port_probe import DynamicPortProbeNode

        return graph.create_node_wrapper(
            DynamicPortProbeNode.class_identity.registry_key, position=(100, 100)
        )

    def test_node_hot_reload_edges_survive_rebuild(
        self, graph_with_library_system: BaseGraph, library_system
    ):
        """After a full node hot reload (NODE_HOT_RELOADED), the node is
        completely rebuilt with new port objects. Edges should survive
        by rebinding to the new ports.
        """
        from haywire.core.graph.types import ChangeReason

        graph = graph_with_library_system
        node_a, node_b = self._create_two_nodes(graph)

        edge = _link(graph, node_a, "bool_outlet", node_b, "bool_inlet")
        assert edge.state.is_valid()

        # Remember old port objects
        old_outlet = self._get_port(node_a, "bool_outlet")

        # Simulate hot reload — rebuilds the entire node
        graph._validation.mark_node_dirty(node_a.node_id, ChangeReason.NODE_HOT_RELOADED)

        # Edge should be valid after rebuild
        assert edge.state.is_valid()
        assert edge.state.is_linked

        # Port objects should be NEW (node was re-instantiated)
        new_outlet = self._get_port(node_a, "bool_outlet")
        assert new_outlet is not old_outlet

        # Edge should be linked at the new port
        assert edge.edge_id in new_outlet.outgoing.linked

        # Edge should be linked at the new port
        assert edge.edge_id in new_outlet.outgoing.linked

    def test_node_hot_reload_adapter_chain_survives(
        self, graph_with_library_system: BaseGraph, library_system
    ):
        """An edge with an adapter chain (bool→int) should survive a hot
        reload of either node, rebuilding its adapter chain against
        the new port objects.
        """
        from haywire.core.graph.types import ChangeReason

        graph = graph_with_library_system
        node_a, node_b = self._create_two_nodes(graph)

        # bool→int requires BoolToIntAdapter
        edge = _link(graph, node_a, "bool_outlet", node_b, "int_inlet")
        assert edge.state.is_valid()
        assert len(edge.edge.chain_adapter_keys) == 1

        # Hot reload the sink node
        graph._validation.mark_node_dirty(node_b.node_id, ChangeReason.NODE_HOT_RELOADED)

        # Edge should survive with adapter chain intact
        assert edge.state.is_valid()
        assert len(edge.edge.chain_adapter_keys) == 1

        # Linked at new ports
        new_inlet = self._get_port(node_b, "int_inlet")
        assert edge.edge_id in new_inlet.incoming.linked

    def test_dynamic_port_removal_detaches_edge(self, graph_with_library_system: BaseGraph, library_system):
        """When a dynamic port is removed via push/pop reconfiguration,
        the edge connected to that port should be detached (unlinked
        from both ports).
        """
        graph = graph_with_library_system
        dyn_node = self._create_dynamic_node(graph)
        node_b, _ = self._create_two_nodes(graph)

        # Connect to dynamic_outlet_1 (exists with default port_count=2)
        edge = _link(graph, dyn_node, "dynamic_outlet_1", node_b, "int_inlet")
        assert edge.state.is_valid()

        # Reconfigure to port_count=1 — removes dynamic_inlet_1, dynamic_outlet_1
        dyn_node.node.ports["port_count"].set_value(1)

        # The dynamic port is gone
        assert "dynamic_outlet_1" not in dyn_node.node.ports

        # Edge should no longer be linked (port was destroyed)
        assert not edge.state.is_linked

    def test_dynamic_port_edge_survives_reconfiguration(
        self, graph_with_library_system: BaseGraph, library_system
    ):
        """When a dynamic port survives push/pop reconfiguration (same ID
        re-added), the edge connected to it should remain valid after
        validation rebuilds it.
        """
        graph = graph_with_library_system
        dyn_node = self._create_dynamic_node(graph)
        node_b, _ = self._create_two_nodes(graph)

        # Connect to dynamic_outlet_0 (always present when count >= 1)
        edge = _link(graph, dyn_node, "dynamic_outlet_0", node_b, "int_inlet")
        assert edge.state.is_valid()

        # Reconfigure to port_count=3 — dynamic_outlet_0 survives, adds 2
        dyn_node.node.ports["port_count"].set_value(3)

        # Port still exists
        assert "dynamic_outlet_0" in dyn_node.node.ports

        # Edge should be valid after rebuild
        assert edge.state.is_valid()
        assert edge.state.is_linked

        # New dynamic ports should also be available
        assert "dynamic_outlet_2" in dyn_node.node.ports

    # ==================================================================
    # LAZY PROPAGATION
    # ==================================================================

    def test_lazy_edge_serialization(self, graph_with_library_system: BaseGraph, library_system):
        """The chosen propagation should survive to_dict()."""
        graph = graph_with_library_system
        node_a, node_b = self._create_two_nodes(graph)

        edge = _link(graph, node_a, "bool_outlet", node_b, "bool_inlet", lazy=True)

        # Serialize and check
        edge_dict = edge.edge.to_dict()
        assert edge_dict["propagation"] == "lazy"

        # Eager edge should serialize as "eager"
        node_c, _ = self._create_two_nodes(graph)
        eager_edge = _link(graph, node_a, "int_outlet", node_c, "int_inlet", lazy=False)
        assert eager_edge.edge.to_dict()["propagation"] == "eager"

    def test_lazy_edge_pulls_on_resolve(self, graph_with_library_system: BaseGraph, library_system):
        """resolve_dirty_data() should pull the latest value through the
        adapter chain from the source outlet.
        """
        graph = graph_with_library_system
        node_a, node_b = self._create_two_nodes(graph)

        # bool→int requires adapter (BoolToIntAdapter)
        edge = _link(graph, node_a, "bool_outlet", node_b, "int_inlet", lazy=True)
        assert edge.state.is_valid()
        assert len(edge.edge.chain_adapter_keys) == 1

        inlet_port = self._get_port(node_b, "int_inlet")
        outlet_port = self._get_port(node_a, "bool_outlet")

        # Set outlet to True — lazy, not pushed yet
        outlet_port.set_value(True)
        original_inlet_value = inlet_port.get_value()

        # Resolve dirty data — should pull and transform
        inlet_port.resolve_dirty_data()

        # Inlet should now have the transformed value (True → 1 via BoolToInt)
        resolved_value = inlet_port.get_value()
        assert resolved_value != original_inlet_value
        assert resolved_value is not None

        # Pending lazy pipes should be cleared
        assert len(inlet_port._pending_lazy_pipes) == 0

    def test_lazy_always_latest(self, graph_with_library_system: BaseGraph, library_system):
        """When outlet changes A→B→C before resolve, lazy inlet should get C
        (always-latest semantics, skipping intermediates).
        """
        graph = graph_with_library_system
        node_a, node_b = self._create_two_nodes(graph)

        edge = _link(graph, node_a, "int_outlet", node_b, "int_inlet", lazy=True)
        assert edge.state.is_valid()

        inlet_port = self._get_port(node_b, "int_inlet")
        outlet_port = self._get_port(node_a, "int_outlet")

        # Change outlet 3 times — lazy, none pushed
        outlet_port.set_value(10)
        outlet_port.set_value(20)
        outlet_port.set_value(30)

        # Resolve — should get latest value (30)
        inlet_port.resolve_dirty_data()

        assert inlet_port.get_value() == 30

    def test_widget_change_fires_on_change_immediately(
        self, graph_with_library_system: BaseGraph, library_system
    ):
        """Widget/programmatic change (no edge_id) with on_change
        should fire on_change immediately, not deferred.
        """
        graph = graph_with_library_system
        dyn_node = self._create_dynamic_node(graph)

        # port_count has on_change='hb_reconfigure'
        config_port = dyn_node.node.ports["port_count"]
        assert config_port.on_change == "hb_reconfigure"

        # Start with 2 dynamic ports
        assert "dynamic_outlet_0" in dyn_node.node.ports
        assert "dynamic_outlet_1" in dyn_node.node.ports

        # Widget change (no edge_id) — should fire on_change immediately
        config_port.set_value(3)

        # Reconfigure should have already happened (immediate on_change)
        assert "dynamic_outlet_2" in dyn_node.node.ports
