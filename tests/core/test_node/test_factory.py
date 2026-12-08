"""Unit tests for NodeFactory.

These tests use DI fixtures but don't load full library system.
"""

from __future__ import annotations

import pytest

from haywire.core.graph.base import BaseGraph
from haywire.core.node import BaseNode, node


@pytest.mark.unit
@pytest.mark.core
class TestNodeFactory:
    """Test NodeFactory functionality."""

    @pytest.mark.integration  # Use integration fixtures
    def test_create_node_basic(
        self,
        graph_with_library_system: BaseGraph,  # Has global DI set up
        library_system,  # Ensures global system is initialized
    ):
        """Test basic node creation with error handling."""
        # Get the GLOBAL registry that NodeWrapper will also use
        node_registry = library_system.get_node_registry()

        # Register a test node
        @node(registry_id="test_node", label="Test Node")
        class TestNode(BaseNode):
            def init(self):
                pass

        # Register in the SAME registry NodeWrapper will use
        node_registry._register_class(
            TestNode,
            TestNode.class_library,
        )

        # Now both the test and NodeWrapper see the same registry
        graph = graph_with_library_system
        created_node = graph.create_node_wrapper("certainly.nonexistent.node", position=(50, 50))

        error_node = node_registry._get_error_node()
        assert error_node is not None  # Now it exists!

        assert created_node is not None
        assert created_node.node.class_identity.registry_key == error_node.class_identity.registry_key
        assert not isinstance(created_node.node, TestNode)
