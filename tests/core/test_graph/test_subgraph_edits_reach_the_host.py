"""An edit made inside a Subgraph reaches the host graph.

The host's own validation never runs for an edit made inside one of its
Subgraphs — the two graphs own separate validation managers, and only the
Graph-node spans both. Without the card reporting it, a host stays clean while
its interior is edited, and a running graph is never reassembled.

A move is the case that pins the contract: it persists (``props.posX/posY``)
but reassembles nothing, so a cascade gated on ``requires_graph_reassembly``
drops it silently.

The expected values come from the docstrings of ``GraphNode._on_definition_validated``,
``ValidationResult.requires_save`` and ``BaseGraph.force_validation``.
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from typing import TYPE_CHECKING, cast

import pytest

from haywire.core.graph.base import BaseGraph
from haywire.core.graph.scheduler import ThreadingTimerScheduler
from haywire.core.graph.subgraph import SubgraphDefinition
from haywire.core.graph.types import ChangeReason
from tests.conftest import make_node
from tests.core.test_graph.graph_setup import HeldScheduler
from tests.wait import wait_until

if TYPE_CHECKING:
    from haywire.barn.builtin.nodes.graph_node import GraphNode

pytestmark = [pytest.mark.integration]

_ADD_FLOAT = "haybale-testing:node:AddFloatProbeNode"
_OUTPUT = "haywire-core:node:SubgraphOutputNode"
_CARD = "haywire-core:node:GraphNode"

#: How long a test that expects nothing gives both debounce windows (50ms each,
#: host after Subgraph) to close. Real time, because a real background timer is
#: what the cascade rides on, and nothing marks the cascade as not coming.
_SETTLE_S = 0.3


def _slot(node) -> str:
    from haywire.barn.builtin.types import ADD

    return next(p.id for p in node.get_all_ports() if p.type_cls is not None and issubclass(p.type_cls, ADD))


@pytest.fixture
def debounced(own_ambient_di) -> Iterator[BaseGraph]:
    """A graph debounced on a background timer, as the studio's graphs are, and marks only coalesce then.

    Drained after the test, so no timer of its own or of its Subgraphs outlives it.
    """
    graph = BaseGraph(filestem="Debounced", validation_scheduler=ThreadingTimerScheduler())
    yield graph
    graph.force_validation()
    graph.cleanup()


@pytest.fixture
def card_over_a_subgraph(debounced: BaseGraph):
    """A host graph carrying a Graph-node, both debounced as the studio runs them."""
    from haywire.barn.builtin.nodes.graph_node import SUBGRAPH_KEY

    graph = debounced
    definition = graph.add_subgraph(SubgraphDefinition(key="sg", label="Group", validation_delay_ms=50.0))
    output_node = make_node(definition, _OUTPUT)
    interior = make_node(definition, _ADD_FLOAT)

    card = make_node(graph, _CARD, node_data={"store": {SUBGRAPH_KEY: "sg"}})
    cast("GraphNode", card.node).reconcile_interface()

    # Drain the setup's own marks rather than sleeping them off: each test
    # subscribes afterwards and must see only what it does itself.
    graph.force_validation()

    return graph, definition, card, output_node, interior


def _record(graph: BaseGraph) -> list:
    """Collect the host's validation batches from here on."""
    seen: list = []
    graph.subscribe_to_validation(seen.append)
    return seen


def test_a_quiet_subgraph_leaves_the_host_alone(card_over_a_subgraph):
    """No edit, no report — the cascade must not fire on its own."""
    graph, _definition, _card, _output_node, _interior = card_over_a_subgraph
    seen = _record(graph)

    time.sleep(_SETTLE_S)

    assert seen == []


def test_moving_a_node_inside_reports_to_the_host(card_over_a_subgraph):
    """A move persists but reassembles nothing, so only ``requires_save`` catches it."""
    graph, definition, _card, _output_node, interior = card_over_a_subgraph
    seen = _record(graph)

    definition.move_node(interior.node_id, 123.0, 456.0)

    assert wait_until(lambda: any(result.requires_save() for result in seen))


@pytest.fixture
def held_card(own_ambient_di):
    """A host debounced on a held timer, carrying a Graph-node whose Subgraph adopts that timer.

    Nothing validates until ``force_validation``, so a test sees exactly which flush carries a mark.
    """
    from haywire.barn.builtin.nodes.graph_node import SUBGRAPH_KEY

    graph = BaseGraph(filestem="Held", validation_scheduler=HeldScheduler())
    definition = graph.add_subgraph(SubgraphDefinition(key="sg", label="Group"))
    make_node(definition, _OUTPUT)
    interior = make_node(definition, _ADD_FLOAT)
    card = make_node(graph, _CARD, node_data={"store": {SUBGRAPH_KEY: "sg"}})
    cast("GraphNode", card.node).reconcile_interface()
    graph.force_validation()
    yield graph, card, interior
    graph.cleanup()


def test_a_forced_flush_leaves_no_content_change_behind(held_card):
    """A save flushes first; a graph-only mark it left queued made the saved file unsaved later (#786).

    The flush may report the change or drop it, which is the owner's choice in #786, but never leave it
    for a later batch.
    """
    graph, card, interior = held_card
    seen = _record(graph)

    interior.mark_value_edited()
    graph.force_validation()
    flushed = list(seen)
    # An unrelated repaint of the host, as the next redraw after a save would be.
    graph.request_node_redraw(card.node_id)
    graph.force_validation()

    assert [r.graph for r in flushed] in ([], [ChangeReason.GRAPH_CONTENT_CHANGED])
    repaint = seen[len(flushed) :]
    assert [r.nodes for r in repaint] == [{card.node_id: ChangeReason.NODE_REDRAW_REQUESTED}]
    assert not any(r.requires_save() for r in repaint)


def test_growing_an_interface_reaches_the_card(card_over_a_subgraph):
    """The card mirrors a port grown inside, without anyone calling reconcile."""
    from haywire.barn.builtin.types import FLOAT

    graph, definition, card, output_node, _interior = card_over_a_subgraph
    seen = _record(graph)

    producer = make_node(definition, _ADD_FLOAT)
    with producer.node.rejig():
        producer.node.add(FLOAT.as_outlet("score", label="Match Score", default=0.6))
    slot_id = _slot(output_node.node)
    definition.create_edge_wrapper(producer.node_id, "score", output_node.node_id, slot_id)

    assert wait_until(
        lambda: f"out_{slot_id}" in card.node.ports and any(result.requires_save() for result in seen)
    )
    assert f"out_{slot_id}" in card.node.ports
    assert any(result.requires_save() for result in seen)


class TestLoadingIsNotAnEdit:
    """Opening a file must not report it as changed.

    The cards are subscribed from ``post_init``, so they are listening while
    the Subgraphs around them are still being populated, and every one of those
    load-time batches looks exactly like a user's edit. The open path flushes
    before it subscribes, which only holds if the flush reaches the Subgraphs
    too and they debounce the way their host does.
    """

    @pytest.fixture
    def loaded(self, graph_with_library_system: BaseGraph, tmp_path):
        """A saved graph carrying a Subgraph, loaded back as the studio opens one."""
        from haywire.barn.builtin.nodes.graph_node import SUBGRAPH_KEY
        from haywire.barn.builtin.types import FLOAT

        source = graph_with_library_system
        definition = source.add_subgraph(
            SubgraphDefinition(key="sg", label="Group", validation_delay_ms=50.0)
        )
        output_node = make_node(definition, _OUTPUT)
        producer = make_node(definition, _ADD_FLOAT)
        with producer.node.rejig():
            producer.node.add(FLOAT.as_outlet("score", label="Match Score", default=0.6))
        definition.create_edge_wrapper(
            producer.node_id, "score", output_node.node_id, _slot(output_node.node)
        )
        card = make_node(source, _CARD, node_data={"store": {SUBGRAPH_KEY: "sg"}})
        cast("GraphNode", card.node).reconcile_interface()
        source.force_validation()

        path = tmp_path / "with_subgraph.haywire"
        source.save_to_file(str(path))
        return str(path)

    def test_the_subgraph_queue_is_empty_after_the_flush(self, loaded, debounced: BaseGraph):
        """``force_validation`` reaches the Subgraphs, or marks land after it."""
        graph = debounced

        graph.load_from_file(loaded)
        graph.force_validation()

        assert graph.subgraphs, "the file loaded no Subgraph"
        for definition in graph.subgraphs.values():
            stats = definition.get_validation_stats()
            assert stats["dirty_nodes"] == 0
            assert stats["dirty_edges"] == 0

    def test_loading_leaves_the_host_clean(self, loaded, debounced: BaseGraph):
        """Nothing a save would record, so the app must not mark the file unsaved."""
        graph = debounced

        graph.load_from_file(loaded)
        graph.force_validation()

        # Subscribed after the flush, exactly as the open path does.
        seen = _record(graph)
        time.sleep(_SETTLE_S)

        assert [r for r in seen if r.requires_save()] == []


class TestAValueEditInsideIsSavedNotReassembled:
    """A value edit inside a Subgraph dirties the host's file but never its flow.

    Run inline (``SyncScheduler``, which the Subgraph adopts from its host), so
    each test sees exactly the host batches its own edit caused.
    """

    @pytest.fixture
    def inline_card(self, graph_with_library_system: BaseGraph):
        from haywire.barn.builtin.nodes.graph_node import SUBGRAPH_KEY, GraphNode

        graph = graph_with_library_system
        definition = graph.add_subgraph(SubgraphDefinition(key="sg", label="Group"))
        make_node(definition, _OUTPUT)
        interior = make_node(definition, _ADD_FLOAT)
        card = make_node(graph, _CARD, node_data={"store": {SUBGRAPH_KEY: "sg"}})
        assert isinstance(card.node, GraphNode)
        card.node.reconcile_interface()
        graph.force_validation()
        return graph, definition, card, interior

    def test_interior_value_edit_forwards_content_changed(self, inline_card):
        """A value edit inside cannot show on the card, so the card is not redrawn."""
        graph, _definition, card, interior = inline_card
        seen = _record(graph)

        interior.mark_value_edited()

        # A synchronous scheduler validates the interior's node mark and graph mark in
        # two batches, so the host hears twice; a timer coalesces them.
        assert {r.graph for r in seen} == {ChangeReason.GRAPH_CONTENT_CHANGED}
        assert all(r.requires_save() and not r.requires_reassembly() for r in seen)
        assert all(card.node_id not in r.nodes for r in seen)

    def test_a_repaint_inside_leaves_the_host_alone(self, inline_card):
        """A bare repaint saves nothing, and an off-stage node cannot show on the card."""
        graph, definition, _card, interior = inline_card
        seen = _record(graph)

        definition.request_node_redraw(interior.node_id)

        assert seen == []

    def test_interior_structure_edit_still_reassembles(self, inline_card):
        """A batch that reassembles the interior redraws the card, whose pins may have changed."""
        graph, definition, card, _interior = inline_card
        seen = _record(graph)

        make_node(definition, _ADD_FLOAT)

        assert ChangeReason.GRAPH_REQUIRE_REASSEMBLY in [r.graph for r in seen]
        assert ChangeReason.NODE_REDRAW_REQUESTED in [r.nodes.get(card.node_id) for r in seen]
