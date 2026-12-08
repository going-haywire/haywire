"""A user's value edit marks the graph unsaved without reassembling it.

A widget or property write changes what a save records, so the app must mark
the file unsaved; it changes no structure, so a running graph must not be
stopped and reassembled for it. ``NODE_VALUE_CHANGED`` (on the edited node) and
``GRAPH_CONTENT_CHANGED`` (on a host, for an edit inside its Subgraph) carry
exactly that: saved, never reassembled.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from haywire.core.graph.base import BaseGraph
from haywire.core.graph.scheduler import SyncScheduler, ThreadingTimerScheduler
from haywire.core.graph.types import ChangeReason, ValidationResult
from tests.conftest import make_node


def _add_float_key() -> str:
    from haybale_testing.nodes.testbed.add_float_probe import AddFloatProbeNode

    return AddFloatProbeNode.class_identity.registry_key


# =============================================================================
# The reasons themselves
# =============================================================================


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
# NodeWrapper.mark_value_edited
# =============================================================================


@pytest.fixture
def held_graph(library_system) -> Iterator[BaseGraph]:
    """A graph whose debounce never fires on its own, so a test drains it explicitly."""
    graph = BaseGraph(
        filestem="g", validation_scheduler=ThreadingTimerScheduler(), validation_delay_ms=60_000
    )
    yield graph
    graph._validation.clear()
    graph.cleanup()


@pytest.mark.integration
def test_value_change_requires_save_not_reassembly(held_graph: BaseGraph) -> None:
    from haybale_testing.nodes.testbed.add_float_probe import AddFloatProbeNode

    wrapper = make_node(held_graph, _add_float_key())
    assert isinstance(wrapper.node, AddFloatProbeNode)
    held_graph._validation.force_immediate_validation()

    wrapper.mark_value_edited()
    result = held_graph._validation.force_immediate_validation()

    assert result is not None
    assert result.nodes == {wrapper.node_id: ChangeReason.NODE_VALUE_CHANGED}
    assert result.graph is ChangeReason.GRAPH_CONTENT_CHANGED
    assert result.requires_save() is True
    assert result.requires_reassembly() is False


@pytest.mark.integration
def test_an_unregistered_node_marks_nothing(held_graph: BaseGraph) -> None:
    wrapper = make_node(held_graph, _add_float_key())
    held_graph._validation.force_immediate_validation()
    wrapper.set_as_registered(False)

    wrapper.mark_value_edited()

    assert held_graph._validation.force_immediate_validation() is None


@pytest.mark.integration
def test_set_property_marks_unsaved(library_system) -> None:
    from haywire.core.graph.editor import Editor
    from haywire.core.undo.config import UndoConfig

    graph = BaseGraph(filestem="g", validation_scheduler=SyncScheduler())
    config = UndoConfig(enable_auto_grouping=False, enable_action_merging=False)
    editor = Editor(graph, library_system.get_node_factory(), undo_config=config)
    try:
        wrapper = make_node(graph, _add_float_key())
        seen: list[ValidationResult] = []
        graph.subscribe_to_validation(seen.append)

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
