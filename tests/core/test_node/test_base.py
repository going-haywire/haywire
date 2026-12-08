"""Unit tests for BaseNode.

Tests the core node functionality.
"""

from __future__ import annotations

import pytest

from haywire.core.graph.base import BaseGraph
from haywire.core.node import NodeFactory

# Note: Full metadata testing depends on implementation


@pytest.mark.integration
@pytest.mark.core
class TestBaseNodeWithLibraries:
    """Test BaseNode with full library system loaded."""

    def test_cleanup_survives_throwing_on_teardown(
        self, graph_with_library_system: BaseGraph, integration_node_factory: NodeFactory
    ):
        """A subclass on_teardown() that raises must not block _cleanup().

        Regression: a node whose init() failed (e.g. a deserialized graph
        referencing a since-removed type key) never ran post_init(), so its
        on_teardown() can hit unset attributes and raise. Previously that
        exception propagated out of _cleanup() and aborted re-instantiation,
        wedging the node so a reset could never recover it.
        """
        available_nodes = integration_node_factory.list_all_nodes()
        if not available_nodes:
            pytest.skip("No nodes available in test libraries")

        wrapper = graph_with_library_system.create_node_wrapper(available_nodes[0], position=(0, 0))
        assert wrapper is not None
        node_instance = wrapper.node

        def boom() -> None:
            raise AttributeError("simulated partial-init teardown failure")

        node_instance.on_teardown = boom  # type: ignore[method-assign]

        # Must not raise, and store cleanup must still run.
        node_instance._cleanup()
        assert len(node_instance._store) == 0
