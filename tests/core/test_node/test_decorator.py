"""Tests for the @node decorator, including inheritance behavior."""

from __future__ import annotations

import pytest

from haywire.core.node import BaseNode, NodeType, node


def test_node_decorator_inheritance_with_override():
    """Test that child can override parent's attributes."""

    @node(
        label="Parent Node",
        description="Parent description",
        menu="test/parent",
        search_tags=["parent"],
        node_type=NodeType.CONTROL,
        is_thread_safe=False,
        is_stateful=True,
    )
    class ParentNode(BaseNode):
        pass

    # Child overrides some attributes
    @node(
        label="Child Node",
        menu="test/child",
        is_thread_safe=True,  # Override behavior
    )
    class ChildNode(ParentNode):
        pass

    # Check overridden identity
    assert ChildNode.class_identity.label == "Child Node"
    assert ChildNode.class_identity.menu == "test/child"

    # Check inherited identity (not overridden)
    assert ChildNode.class_identity.description == "Parent description"
    assert ChildNode.class_identity.search_tags == ["parent"]

    # Check overridden behavior
    assert ChildNode.class_behavior.is_thread_safe is True

    # Check inherited behavior (not overridden)
    assert ChildNode.class_behavior.node_type == NodeType.CONTROL
    assert ChildNode.class_behavior.is_control_node is True
    assert ChildNode.class_behavior.is_stateful is True


def test_node_decorator_registry_id_not_inherited():
    """A child that declares no registry_id gets its own, from its class name.

    Inheriting the parent's would re-derive the parent's registry_key under the
    child's name, and whichever class registered second would be refused as a
    duplicate key — the collision MacroNode hit against GraphNode.
    """

    @node()
    class ParentNode(BaseNode):
        pass

    @node()
    class ChildNode(ParentNode):
        pass

    assert ParentNode.class_identity.registry_id == "ParentNode"
    assert ChildNode.class_identity.registry_id == "ChildNode"
    assert ParentNode.class_identity.registry_key != ChildNode.class_identity.registry_key


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
