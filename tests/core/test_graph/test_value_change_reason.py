"""A user's value edit marks the graph unsaved without reassembling it.

A widget or property write changes what a save records, so the app must mark
the file unsaved; it changes no structure, so a running graph must not be
stopped and reassembled for it. ``NODE_VALUE_CHANGED`` (on the edited node) and
``GRAPH_CONTENT_CHANGED`` (on a host, for an edit inside its Subgraph) carry
exactly that: saved, never reassembled. The expected values are the docstrings of
``ChangeReason``, ``ValidationResult``, ``NodeWrapper.mark_value_edited`` and
``ValidationManager.mark_graph_dirty``.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

import pytest

from haywire.core.graph.base import BaseGraph
from haywire.core.graph.scheduler import SyncScheduler
from haywire.core.graph.subgraph import SubgraphDefinition
from haywire.core.graph.types import ChangeReason, ValidationResult
from haywire.core.node.node_wrapper import NodeWrapper
from tests.conftest import make_node
from tests.core.test_graph.graph_setup import HeldScheduler

_VALUE_REASONS = [ChangeReason.NODE_VALUE_CHANGED, ChangeReason.GRAPH_CONTENT_CHANGED]
_OUTPUT = "haywire-core:node:SubgraphOutputNode"
_CARD = "haywire-core:node:GraphNode"


def _add_float_key() -> str:
    from haybale_testing.nodes.testbed.add_float_probe import AddFloatProbeNode

    return AddFloatProbeNode.class_identity.registry_key


# =============================================================================
# The reasons themselves
# =============================================================================


@pytest.mark.unit
@pytest.mark.parametrize("reason", _VALUE_REASONS)
def test_value_reasons_save_but_neither_repaint_nor_reassemble(reason: ChangeReason) -> None:
    assert reason.is_visual_only() is False
    assert reason.requires_graph_reassembly() is False
    assert reason.requires_redraw() is False


@pytest.mark.unit
def test_requires_reassembly_reads_every_collection() -> None:
    assert ValidationResult().requires_reassembly() is False
    assert ValidationResult(nodes={"n1": ChangeReason.NODE_ADDED}).requires_reassembly() is True
    assert ValidationResult(edges={"e1": ChangeReason.EDGE_REMOVED}).requires_reassembly() is True
    assert ValidationResult(graph=ChangeReason.GRAPH_REQUIRE_REASSEMBLY).requires_reassembly() is True


@pytest.mark.unit
def test_requires_reassembly_ignores_saved_but_structureless_changes() -> None:
    result = ValidationResult(
        nodes={"n1": ChangeReason.NODE_VALUE_CHANGED, "n2": ChangeReason.NODE_MOVED},
        edges={"e1": ChangeReason.EDGE_STYLE_CHANGED},
        graph=ChangeReason.GRAPH_CONTENT_CHANGED,
    )

    assert result.requires_save() is True
    assert result.requires_reassembly() is False


# =============================================================================
# A host's graph mark, when its Subgraph edits structure and a value in one window
# =============================================================================


@dataclass
class _Host:
    graph: BaseGraph
    definition: SubgraphDefinition
    interior: NodeWrapper


@pytest.fixture
def held_host(own_ambient_di) -> Iterator[_Host]:
    """A host carrying a Graph-node over a Subgraph, both on a clock that never fires.

    The Subgraph adopts its host's scheduler, so each ``definition.force_validation()``
    runs one interior batch, and the card's report waits in the host until the test
    drains it.
    """
    from haywire.barn.builtin.nodes.graph_node import SUBGRAPH_KEY, GraphNode

    graph = BaseGraph(filestem="host", validation_scheduler=HeldScheduler())
    definition = graph.add_subgraph(SubgraphDefinition(key="sg", label="Group"))
    make_node(definition, _OUTPUT)
    interior = make_node(definition, _add_float_key())
    card = make_node(graph, _CARD, node_data={"store": {SUBGRAPH_KEY: "sg"}})
    assert isinstance(card.node, GraphNode)
    card.node.reconcile_interface()
    graph.force_validation()
    yield _Host(graph, definition, interior)
    graph.cleanup()


def _structure_edit(host: _Host) -> None:
    make_node(host.definition, _add_float_key())
    host.definition.force_validation()


def _value_edit(host: _Host) -> None:
    host.interior.mark_value_edited()
    host.definition.force_validation()


@pytest.mark.integration
@pytest.mark.parametrize(
    "edits",
    [(_structure_edit, _value_edit), (_value_edit, _structure_edit)],
    ids=["value after structure", "structure after value"],
)
def test_a_value_edit_never_cancels_a_pending_reassembly(held_host: _Host, edits) -> None:
    """Both land in the host's one window; whichever comes first, the host reassembles."""
    seen: list[ValidationResult] = []
    held_host.graph.subscribe_to_validation(seen.append)

    for edit in edits:
        edit(held_host)
    held_host.graph.force_validation()

    (result,) = seen
    assert result.graph is ChangeReason.GRAPH_REQUIRE_REASSEMBLY


# =============================================================================
# NodeWrapper.mark_value_edited
# =============================================================================


@pytest.fixture
def held_graph(own_ambient_di) -> Iterator[BaseGraph]:
    """A graph whose debounce never fires on its own, so a test drains it explicitly."""
    graph = BaseGraph(filestem="g", validation_scheduler=HeldScheduler())
    yield graph
    graph.cleanup()


def _batches(graph: BaseGraph) -> list[ValidationResult]:
    seen: list[ValidationResult] = []
    graph.subscribe_to_validation(seen.append)
    return seen


@pytest.mark.integration
def test_value_change_requires_save_not_reassembly(held_graph: BaseGraph) -> None:
    wrapper = make_node(held_graph, _add_float_key())
    held_graph.force_validation()
    seen = _batches(held_graph)

    wrapper.mark_value_edited()
    held_graph.force_validation()

    (result,) = seen
    assert result.nodes == {wrapper.node_id: ChangeReason.NODE_VALUE_CHANGED}
    assert result.graph is ChangeReason.GRAPH_CONTENT_CHANGED
    assert result.requires_save() is True
    assert result.requires_reassembly() is False


@pytest.mark.integration
def test_an_unregistered_node_marks_nothing(held_graph: BaseGraph) -> None:
    wrapper = make_node(held_graph, _add_float_key())
    held_graph.force_validation()
    wrapper.set_as_registered(False)
    seen = _batches(held_graph)

    wrapper.mark_value_edited()
    held_graph.force_validation()

    assert seen == []


@pytest.mark.integration
def test_set_property_marks_unsaved(own_ambient_di, library_system) -> None:
    from haywire.core.graph.editor import Editor
    from haywire.core.undo.config import UndoConfig

    graph = BaseGraph(filestem="g", validation_scheduler=SyncScheduler())
    config = UndoConfig(enable_auto_grouping=False, enable_action_merging=False)
    editor = Editor(graph, library_system.get_node_factory(), undo_config=config)
    try:
        wrapper = make_node(graph, _add_float_key())
        seen = _batches(graph)

        assert editor.set_property(wrapper.node_id, "value_a", 3.0) is True
        # A synchronous scheduler validates the node mark and the graph mark in two batches.
        assert [r.nodes for r in seen if r.nodes] == [{wrapper.node_id: ChangeReason.NODE_VALUE_CHANGED}]
        assert all(r.requires_save() for r in seen)
        assert not any(r.requires_reassembly() for r in seen)

        seen.clear()
        assert editor.undo() is True
        assert [r.nodes for r in seen if r.nodes] == [{wrapper.node_id: ChangeReason.NODE_VALUE_CHANGED}]
    finally:
        graph.cleanup()


@pytest.mark.integration
def test_redraw_prop_edit_marks_unsaved(held_graph: BaseGraph, library_system) -> None:
    """In one batch a label edit's redraw mark outranks the value mark; the graph mark carries the save."""
    from haywire.core.graph.editor import Editor
    from haywire.core.undo.config import UndoConfig

    config = UndoConfig(enable_auto_grouping=False, enable_action_merging=False)
    editor = Editor(held_graph, library_system.get_node_factory(), undo_config=config)
    wrapper = make_node(held_graph, _add_float_key())
    held_graph.force_validation()
    seen = _batches(held_graph)

    assert editor.set_property(wrapper.node_id, "label", "renamed") is True
    held_graph.force_validation()

    (result,) = seen
    assert result.requires_save() is True
    assert result.requires_reassembly() is False
