"""A batch lists the nodes a user edited a value of, even when a redraw is what it reports for them.

A panel follows a node's redraw, except one caused by the user's own edit: rebuilding
the panel then would destroy the field being typed in. ``ValidationResult.edited_nodes``
is what tells the two apart, since a redraw outranks the value edit in ``nodes``. The
expected values are its docstring's and ``ValidationManager.mark_node_dirty``'s.

The graph holds its clock, so the marks a test makes share one batch, run by
``force_validation``.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from haywire.core.access import LevelMode
from haywire.core.graph.base import BaseGraph
from haywire.core.graph.editor import Editor
from haywire.core.graph.types import ChangeReason, ValidationResult
from haywire.core.node.node_wrapper import NodeWrapper
from tests.conftest import edit_route, make_node
from tests.core.test_graph.graph_setup import HeldScheduler

pytestmark = pytest.mark.integration

_ADD_FLOAT = "haybale-testing:node:AddFloatProbeNode"


@pytest.fixture
def graph(own_ambient_di) -> Iterator[BaseGraph]:
    graph = BaseGraph("G", validation_scheduler=HeldScheduler())
    yield graph
    graph.cleanup()


@pytest.fixture
def node(graph: BaseGraph) -> NodeWrapper:
    wrapper = make_node(graph, _ADD_FLOAT)
    graph.force_validation()
    return wrapper


@pytest.fixture
def seen(graph: BaseGraph, node: NodeWrapper) -> list[ValidationResult]:
    """The batches from the node's first edit on."""
    batches: list[ValidationResult] = []
    graph.subscribe_to_validation(batches.append)
    return batches


def test_a_value_edit_outranked_by_a_redraw_is_still_listed(graph, node, seen):
    node.mark_value_edited()
    graph.request_node_redraw(node.node_id)
    graph.force_validation()

    (result,) = seen
    assert result.nodes == {node.node_id: ChangeReason.NODE_REDRAW_REQUESTED}
    assert result.edited_nodes == {node.node_id}


def test_a_redraw_alone_lists_no_edited_node(graph, node, seen):
    graph.request_node_redraw(node.node_id)
    graph.force_validation()

    (result,) = seen
    assert result.edited_nodes == frozenset()


def test_the_next_batch_starts_with_no_edited_node(graph, node, seen):
    node.mark_value_edited()
    graph.force_validation()

    graph.request_node_redraw(node.node_id)
    graph.force_validation()

    assert [result.edited_nodes for result in seen] == [{node.node_id}, frozenset()]


def test_typing_a_label_redraws_the_node_and_lists_it_as_edited(graph, node, seen, library_system):
    """A label is a field whose change redraws the card; the same batch carries the user's edit."""
    route = edit_route(Editor(graph, library_system.get_node_factory()))

    assert route.set_setting(node.node.props, "label", "Mixer", minimum=LevelMode.EDIT)
    graph.force_validation()

    (result,) = seen
    assert result.nodes[node.node_id] is ChangeReason.NODE_REDRAW_REQUESTED
    assert node.node_id in result.edited_nodes
