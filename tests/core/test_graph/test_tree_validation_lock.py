"""Every graph of one tree validates under one lock, so a host and its Subgraphs never validate at once.

The invariant is *Graph — Architecture*'s (``docs/architecture/graph/graph-arch.md``,
*Invariants*): the two graphs a card spans never validate at once. Each test starts a
Subgraph's batch on another thread while the host's batch runs, and reads the order the
two batches told their subscribers.
"""

from __future__ import annotations

import threading

import pytest

from haywire.core.graph.base import BaseGraph
from haywire.core.graph.subgraph import SubgraphDefinition
from tests.conftest import make_node

pytestmark = pytest.mark.integration

_ADD = "haybale-testing:node:AddFloatProbeNode"

_GIVEN_S = 0.2
"""How long the host's batch gives a Subgraph's batch to run, if nothing holds it back.

A blocked thread sends no event, so this is a wait for something that must not happen
(``tests/README.md``, *Waiting*). A loaded machine that starts the other thread late only
makes the test pass when it should fail, never the other way round.
"""


def _direct(graph: BaseGraph) -> SubgraphDefinition:
    return graph.add_subgraph(SubgraphDefinition(key="sg", label="G"))


def _nested_added_first(graph: BaseGraph) -> SubgraphDefinition:
    """A Subgraph nested in another before the outer one joins the tree, as a file loads them."""
    outer = SubgraphDefinition(key="sg_outer", label="Outer")
    inner = outer.add_subgraph(SubgraphDefinition(key="sg_inner", label="Inner"))
    graph.add_subgraph(outer)
    return inner


@pytest.mark.parametrize("build", [_direct, _nested_added_first], ids=["direct", "nested"])
def test_a_subgraph_batch_waits_while_its_host_validates(graph_with_library_system, build):
    graph = graph_with_library_system
    definition = build(graph)
    inside = make_node(definition, _ADD)
    host_node = make_node(graph, _ADD)
    graph.force_validation()
    order: list[str] = []

    def subgraph_batch() -> None:
        definition.request_node_redraw(inside.node_id)
        definition.force_validation()

    worker = threading.Thread(target=subgraph_batch, daemon=True)

    def on_host_batch(_result: object) -> None:
        order.append("host begins")
        worker.start()
        worker.join(timeout=_GIVEN_S)
        order.append("host ends")

    graph.subscribe_to_validation(on_host_batch)
    definition.subscribe_to_validation(lambda _result: order.append("subgraph"))
    graph.request_node_redraw(host_node.node_id)
    worker.join(timeout=10)

    assert not worker.is_alive()
    assert order == ["host begins", "host ends", "subgraph"]
