"""An element removed and added again within one validation batch is reported added.

The expected values come from the docstring of ``ValidationManager._set_reason``: "An add
after a removal replaces it: the element exists again, so the pass must treat it as added
(an edge removed and re-linked to the same pins, an undone delete)". The other order keeps
the removal, which outranks an add (``ChangeReason.get_priority``). Each test holds the
graph's clock (``HeldScheduler``), so both marks land in the one batch ``force_validation``
runs, and reads what that batch told a subscriber.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from haywire.core.graph.base import BaseGraph
from haywire.core.graph.types import ChangeReason, ValidationResult
from tests.conftest import make_edge, make_node
from tests.core.test_graph.graph_setup import HeldScheduler

pytestmark = pytest.mark.integration

_ADD = "haybale-testing:node:AddFloatProbeNode"


@pytest.fixture
def held_graph(own_ambient_di) -> Iterator[BaseGraph]:
    graph = BaseGraph(filestem="Readd", validation_scheduler=HeldScheduler())
    yield graph
    graph.cleanup()


def _next_batch(graph: BaseGraph) -> ValidationResult:
    """Run the queued marks as one batch and return what it told its subscribers."""
    seen: list[ValidationResult] = []
    graph.subscribe_to_validation(seen.append)
    try:
        graph.force_validation()
    finally:
        graph.unsubscribe_from_validation(seen.append)
    (result,) = seen
    return result


def test_an_edge_removed_and_relinked_in_one_batch_is_reported_added(held_graph: BaseGraph):
    a = make_node(held_graph, _ADD, position=(0, 0))
    b = make_node(held_graph, _ADD, position=(300, 0))
    edge = make_edge(held_graph, a.node_id, "result", b.node_id, "value_a")
    held_graph.force_validation()

    held_graph.remove_edge_wrapper(edge.edge_id)
    relinked = make_edge(held_graph, a.node_id, "result", b.node_id, "value_a")
    assert relinked.edge_id == edge.edge_id  # the same pins make the same edge

    assert _next_batch(held_graph).edges == {edge.edge_id: ChangeReason.EDGE_ADDED}


def test_a_node_removed_and_added_back_in_one_batch_is_reported_added(held_graph: BaseGraph):
    """An undone delete adds the same node back."""
    wrapper = make_node(held_graph, _ADD)
    held_graph.force_validation()

    held_graph.remove_node_wrapper(wrapper)
    held_graph.add_node_wrapper(wrapper)

    assert _next_batch(held_graph).nodes[wrapper.node_id] is ChangeReason.NODE_ADDED


def test_an_edge_added_and_removed_in_one_batch_is_reported_removed(held_graph: BaseGraph):
    a = make_node(held_graph, _ADD, position=(0, 0))
    b = make_node(held_graph, _ADD, position=(300, 0))
    held_graph.force_validation()

    edge = make_edge(held_graph, a.node_id, "result", b.node_id, "value_a")
    held_graph.remove_edge_wrapper(edge.edge_id)

    assert _next_batch(held_graph).edges == {edge.edge_id: ChangeReason.EDGE_REMOVED}
