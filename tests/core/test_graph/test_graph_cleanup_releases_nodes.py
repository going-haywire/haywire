"""A discarded graph lets go of its nodes: ``cleanup()`` releases every wrapper.

The expected values come from the docstrings of ``BaseGraph.cleanup`` and
``NodeWrapper.cleanup`` ("Release the node instance and the factory subscription"). The
session node factory outlives every graph, so a wrapper it still holds a subscription of
would live, and hear its class's reloads, as long as the session. What the test reads is
that nothing holds the wrappers, their nodes or their settings bags once the test drops its
own references.
"""

from __future__ import annotations

import gc
import weakref

import pytest

from haywire.core.graph.base import BaseGraph
from haywire.core.graph.scheduler import SyncScheduler

pytestmark = pytest.mark.integration


def _key() -> str:
    from haybale_testing.nodes.testbed.print_probe import PrintProbeNode

    return PrintProbeNode.class_identity.registry_key


def _graph_with_two_nodes() -> tuple[BaseGraph, list[weakref.ref]]:
    """A graph of two nodes, and weak references to each wrapper, node and props bag."""
    graph = BaseGraph(filestem="Discarded", validation_scheduler=SyncScheduler())
    refs: list[weakref.ref] = []
    for _ in range(2):
        wrapper = graph.create_node_wrapper(_key())
        assert wrapper is not None
        refs += [weakref.ref(wrapper), weakref.ref(wrapper.node), weakref.ref(wrapper.node.props)]
    return graph, refs


def test_cleanup_releases_every_node(own_ambient_di):
    graph, refs = _graph_with_two_nodes()
    gc.collect()
    assert all(ref() is not None for ref in refs)  # the graph still holds them

    graph.cleanup()
    del graph
    gc.collect()

    assert [ref() for ref in refs] == [None] * len(refs)
