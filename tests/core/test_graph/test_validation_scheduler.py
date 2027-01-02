"""Which thread a graph validates on: the scheduler it was given, or a background timer.

The scheduler is the debounce strategy of the validation pipeline (ADR 0002). The
expected behaviour comes from the docstrings of ``BaseGraph.__init__`` (the default is a
background ``threading.Timer``), ``SyncScheduler`` (a mark validates inline) and
``BaseGraph.add_subgraph`` (a Subgraph adopts its host's scheduler). Each test reads the
thread a subscriber is called on. How a burst of marks is debounced, and capped, is
``test_debounce_under_a_stream.py``'s.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator

import pytest

from haywire.core.graph.base import BaseGraph
from haywire.core.graph.scheduler import SyncScheduler
from haywire.core.graph.subgraph import SubgraphDefinition
from tests.conftest import make_node
from tests.wait import wait_until

pytestmark = pytest.mark.integration

_ADD = "haybale-testing:node:AddFloatProbeNode"


class _Threads:
    """The thread each of a graph's batches told its subscribers on."""

    def __init__(self, graph: BaseGraph) -> None:
        self.seen: list[threading.Thread] = []
        graph.subscribe_to_validation(lambda _result: self.seen.append(threading.current_thread()))


@pytest.fixture
def graphs(own_ambient_di) -> Iterator[list[BaseGraph]]:
    """The test's graphs, drained and released after it, so no timer of theirs outlives it."""
    made: list[BaseGraph] = []
    yield made
    for graph in made:
        graph.force_validation()
        graph.cleanup()


def test_a_graph_with_no_scheduler_validates_on_a_background_timer(graphs):
    graph = BaseGraph("G")
    graphs.append(graph)
    batches = _Threads(graph)

    make_node(graph, _ADD)

    assert wait_until(lambda: batches.seen), "the timer never ran the batch"
    assert batches.seen[0] is not threading.current_thread()


def test_a_sync_graph_validates_inside_the_mark(graphs):
    """No debounce and no ``force_validation``: the subscriber hears within the call that marked."""
    graph = BaseGraph("G", validation_scheduler=SyncScheduler())
    graphs.append(graph)
    batches = _Threads(graph)

    make_node(graph, _ADD)

    assert batches.seen == [threading.current_thread()]
    assert graph.get_validation_stats()["pending_validation"] is False


def test_a_subgraph_adopts_its_hosts_scheduler(graphs):
    """A Subgraph must validate on the same thread as the graph hosting it.

    The two validations reach each other through the Graph-node card that
    spans them, so a definition left on the default background timer while its
    host validates inline takes the card's ``NodeWrapper._lock`` and the host's
    validation lock in the opposite order to the host. That deadlocked the
    suite roughly 1 parallel run in 13, always under load
    (``.insights/project_subgraph_scheduler_deadlock.md``).

    Most callers build a ``SubgraphDefinition`` with no scheduler of its own
    (only the deserialization path passed one), so ``add_subgraph`` is what
    makes this hold for all of them.
    """
    host = BaseGraph("host", validation_scheduler=SyncScheduler())
    graphs.append(host)
    definition = host.add_subgraph(SubgraphDefinition(key="sg", label="G"))
    batches = _Threads(definition)

    make_node(definition, _ADD)

    assert batches.seen == [threading.current_thread()]


def test_a_subgraph_of_a_graph_with_no_scheduler_keeps_the_timer(graphs):
    """Adopting must not force a scheduler on a host that never chose one."""
    host = BaseGraph("host")
    graphs.append(host)
    definition = host.add_subgraph(SubgraphDefinition(key="sg", label="G"))
    batches = _Threads(definition)

    make_node(definition, _ADD)

    assert wait_until(lambda: batches.seen), "the timer never ran the batch"
    assert batches.seen[0] is not threading.current_thread()


def test_every_subgraph_of_a_tree_adopts_its_hosts_scheduler(graphs):
    """A Subgraph nested before its outer one joins a host validates on the host's scheduler (#785).

    A deeper Subgraph reaches its own host through a Graph-node card just as
    the direct child does, so it needs the same thread for the reason
    ``test_a_subgraph_adopts_its_hosts_scheduler`` gives. The tree grows
    either way: a tree attached whole, and a Subgraph added into one that
    already sits in the host.
    """
    host = BaseGraph("host", validation_scheduler=SyncScheduler())
    graphs.append(host)
    outer = SubgraphDefinition(key="sg_outer", label="Outer")
    inner = outer.add_subgraph(SubgraphDefinition(key="sg_inner", label="Inner"))
    host.add_subgraph(outer)
    later = outer.add_subgraph(SubgraphDefinition(key="sg_later", label="Later"))
    nested_before, added_after = _Threads(inner), _Threads(later)

    make_node(inner, _ADD)
    make_node(later, _ADD)

    assert nested_before.seen == [threading.current_thread()]
    assert added_after.seen == [threading.current_thread()]
