"""An edit made inside a Subgraph reaches the host graph.

The host's own validation never runs for an edit made inside one of its
Subgraphs — the two graphs own separate validation managers, and only the
Graph-node spans both. Without the card reporting it, a host stays clean while
its interior is edited, and a running graph is never reassembled.

A move is the case that pins the contract: it persists (``props.posX/posY``)
but reassembles nothing, so a cascade gated on ``requires_graph_reassembly``
drops it silently.
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import patch

import pytest

from haywire.core.graph.base import BaseGraph
from haywire.core.graph.subgraph import SubgraphDefinition
from haywire.core.graph.types import ChangeReason
from tests.conftest import make_node

if TYPE_CHECKING:
    pass

pytestmark = [pytest.mark.integration]

_ADD_FLOAT = "haybale-testing:node:AddFloatProbeNode"
_OUTPUT = "haywire-core:node:SubgraphOutputNode"
_CARD = "haywire-core:node:GraphNode"


def _slot(node) -> str:
    from haywire.barn.builtin.types import ADD

    return next(p.id for p in node.get_all_ports() if p.type_cls is not None and issubclass(p.type_cls, ADD))


def _record(graph: BaseGraph) -> list:
    """Collect the host's validation batches from here on."""
    seen: list = []
    graph.subscribe_to_validation(seen.append)
    return seen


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
        graph, _definition, card, interior = inline_card
        seen = _record(graph)

        with patch.object(card, "redraw") as redraw:
            interior.mark_value_edited()

        # A synchronous scheduler validates the interior's node mark and graph mark in
        # two batches, so the host hears twice; a timer coalesces them.
        assert {r.graph for r in seen} == {ChangeReason.GRAPH_CONTENT_CHANGED}
        assert all(r.requires_save() and not r.requires_reassembly() for r in seen)
        redraw.assert_not_called()

    def test_interior_structure_edit_still_reassembles(self, inline_card):
        graph, definition, card, _interior = inline_card
        seen = _record(graph)

        with patch.object(card, "redraw") as redraw:
            make_node(definition, _ADD_FLOAT)

        assert ChangeReason.GRAPH_REQUIRE_REASSEMBLY in [r.graph for r in seen]
        redraw.assert_called()
