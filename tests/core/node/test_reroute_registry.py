"""Reroute discovery via the _is_reroute identity flag + registry/factory."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.unit


def test_registry_tracks_reroute_node():
    """Registering a node with _is_reroute makes it discoverable via _get_reroute_node."""
    from haywire.core.node import BaseNode, NodeType, node
    from haywire.core.node.registry import NodeRegistry

    reg = NodeRegistry()

    @node(node_type=NodeType.REROUTE, _is_reroute=True)
    class _RR(BaseNode):
        def init(self) -> None:
            pass

        def worker(self, context):
            return None

    assert reg._get_reroute_node() is None
    reg._register_class(_RR)
    assert reg._get_reroute_node() is _RR


def test_registry_clears_reroute_on_unregister():
    from haywire.core.node import BaseNode, NodeType, node
    from haywire.core.node.registry import NodeRegistry

    reg = NodeRegistry()

    @node(node_type=NodeType.REROUTE, _is_reroute=True)
    class _RR(BaseNode):
        def init(self) -> None:
            pass

        def worker(self, context):
            return None

    key = reg._register_class(_RR)
    assert reg._get_reroute_node() is _RR
    reg._unregister_class(key)
    assert reg._get_reroute_node() is None
