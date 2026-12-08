"""A subscription crosses a Group's boundary at wiring time, and unlinking either side unsubscribes."""

from __future__ import annotations

import pytest

from tests.conftest import make_node
from tests.core.test_graph.callback_group import EMIT, LISTEN, build_group, subscriptions

pytestmark = pytest.mark.integration


@pytest.fixture
def inward(graph_with_library_system):
    """A listener outside subscribed, through the card, to an emitter inside."""
    group = build_group(graph_with_library_system)
    emitter = make_node(group.definition, EMIT)
    group.definition.create_edge_wrapper(
        group.input_node.node_id, "sub_in", emitter.node_id, "edge_callback"
    )
    listener = make_node(group.graph, LISTEN)
    outer = group.graph.create_edge_wrapper(
        listener.node_id, "listen_callback", group.card.node_id, "in_sub_in"
    )
    return group, listener, emitter, outer


@pytest.fixture
def through(graph_with_library_system):
    """A listener and an emitter outside, the subscription passing through the Group.

    A listener cannot sit inside a Subgraph (containment rules out EVENT nodes), so
    a subscription crosses outward only on its way through.
    """
    group = build_group(graph_with_library_system)
    inner = group.definition.create_edge_wrapper(
        group.input_node.node_id, "sub_in", group.output_node.node_id, "sub_out"
    )
    listener = make_node(group.graph, LISTEN)
    group.graph.create_edge_wrapper(listener.node_id, "listen_callback", group.card.node_id, "in_sub_in")
    emitter = make_node(group.graph, EMIT)
    group.graph.create_edge_wrapper(group.card.node_id, "out_sub_out", emitter.node_id, "edge_callback")
    return group, listener, emitter, inner


class TestInward:
    def test_the_emitter_inside_hears_the_listener_outside(self, inward):
        _group, listener, emitter, _outer = inward

        assert subscriptions(emitter) == [listener.node.value("listen_callback")]

    def test_removing_the_outer_edge_unsubscribes(self, inward):
        group, _listener, emitter, outer = inward

        group.graph.remove_edge_wrapper(outer.edge_id)

        assert subscriptions(emitter) == []
