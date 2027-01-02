"""A new edge whose port is retyped before the next validation pass is built again for the new type.

The expected values come from ``ValidationManager._run_batch_locked``'s rule for an added
edge ("A node may have retyped a port from on_connect while the new edge linked, after its
chain was built: build it again for the new type") and ``EdgeWrapper.built_for_current_ports``.
The graph's clock is held (``HeldScheduler``), so the retype lands before the batch that
``force_validation`` runs.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from haywire.barn.builtin.types import PATH
from haywire.core.graph.base import BaseGraph
from haywire.core.types.enums import Propagation
from tests.conftest import make_node
from tests.core.test_graph.graph_setup import HeldScheduler

pytestmark = pytest.mark.integration

_ADD = "haybale-testing:node:AddFloatProbeNode"


@pytest.fixture
def held_graph(own_ambient_di) -> Iterator[BaseGraph]:
    graph = BaseGraph(filestem="g", validation_scheduler=HeldScheduler())
    yield graph
    graph.cleanup()


def test_a_port_retyped_after_its_new_edge_was_built_rebuilds_the_edge(held_graph: BaseGraph):
    source = make_node(held_graph, _ADD)
    sink = make_node(held_graph, _ADD)
    held_graph.force_validation()
    # Lazy, so re-adding the port does not push a value through the old chain.
    edge = held_graph.create_edge_wrapper(
        source.node_id, "result", sink.node_id, "value_a", propagation=Propagation.LAZY
    )
    assert edge is not None
    assert edge.is_valid()

    # As a node does from on_connect: same port id, a type with no way into FLOAT.
    with source.node.rejig(include=["result"]):
        source.node.add(PATH.as_outlet("result", label="Result"))
    assert not edge.built_for_current_ports()

    held_graph.force_validation()

    assert edge.built_for_current_ports()
    assert not edge.is_valid()
