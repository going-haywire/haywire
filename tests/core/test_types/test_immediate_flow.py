"""Which wire roles are immediate, and which ports cache it."""

from __future__ import annotations

import pytest


@pytest.mark.integration
class TestPortsCacheImmediacy:
    def test_an_edge_into_a_pooled_callback_inlet_fires_on_change_at_once(
        self, graph_with_library_system, library_system
    ):
        from haybale_testing.nodes.testbed.callback_emit_probe import CallbackEmitProbeNode
        from haybale_testing.nodes.testbed.callback_event_probe import CallbackEventProbeNode

        graph = graph_with_library_system
        event = graph.create_node_wrapper(
            CallbackEventProbeNode.class_identity.registry_key, position=(0, 0)
        )
        emit = graph.create_node_wrapper(
            CallbackEmitProbeNode.class_identity.registry_key, position=(300, 0)
        )
        emit.node.callback_index = 5  # the inlet's on_change handler, printout(), resets it to 0

        graph.create_edge_wrapper(event.node_id, "listen_callback", emit.node_id, "edge_callback")

        assert emit.node.callback_index == 0
