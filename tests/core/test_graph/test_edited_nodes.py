"""A batch lists the nodes a user edited a value of, even when a redraw is what it reports for them.

A panel follows a node's redraw, except one caused by the user's own edit: rebuilding
the panel then would destroy the field being typed in. ``ValidationResult.edited_nodes``
is what tells the two apart, since a redraw outranks the value edit in ``nodes``.
"""

from __future__ import annotations

from collections.abc import Callable
from unittest.mock import MagicMock

import pytest

from haywire.core.graph.base import BaseGraph
from haywire.core.graph.editor import Editor
from haywire.core.graph.types import ChangeReason, ValidationResult
from tests.conftest import edit_route, make_node

_ADD_FLOAT = "haybale-testing:node:AddFloatProbeNode"


class _HeldScheduler:
    """Holds the scheduled batch until the test runs it, so several marks share one batch."""

    def __init__(self) -> None:
        self.pending: Callable[[], object] | None = None

    def schedule(self, delay_seconds: float, fn: Callable[[], object]) -> MagicMock:
        self.pending = fn
        return MagicMock()

    def run(self) -> None:
        fn, self.pending = self.pending, None
        assert fn is not None, "no batch was scheduled"
        fn()


def _held_graph() -> tuple[BaseGraph, _HeldScheduler, list[ValidationResult]]:
    scheduler = _HeldScheduler()
    graph = BaseGraph("G", validation_scheduler=scheduler)
    seen: list[ValidationResult] = []
    graph.subscribe_to_validation(seen.append)
    return graph, scheduler, seen


@pytest.mark.unit
def test_a_value_edit_outranked_by_a_redraw_is_still_listed():
    graph, scheduler, seen = _held_graph()

    graph._validation.mark_node_dirty("n1", ChangeReason.NODE_VALUE_CHANGED)
    graph._validation.mark_node_dirty("n1", ChangeReason.NODE_REDRAW_REQUESTED)
    scheduler.run()

    assert seen[-1].nodes == {"n1": ChangeReason.NODE_REDRAW_REQUESTED}
    assert seen[-1].edited_nodes == {"n1"}


@pytest.mark.unit
def test_a_redraw_alone_lists_no_edited_node():
    graph, scheduler, seen = _held_graph()

    graph._validation.mark_node_dirty("n1", ChangeReason.NODE_REDRAW_REQUESTED)
    scheduler.run()

    assert seen[-1].edited_nodes == frozenset()


@pytest.mark.unit
def test_the_next_batch_starts_with_no_edited_node():
    graph, scheduler, seen = _held_graph()
    graph._validation.mark_node_dirty("n1", ChangeReason.NODE_VALUE_CHANGED)
    scheduler.run()

    graph._validation.mark_node_dirty("n1", ChangeReason.NODE_REDRAW_REQUESTED)
    scheduler.run()

    assert seen[-1].edited_nodes == frozenset()


@pytest.mark.integration
def test_typing_a_label_redraws_the_node_and_lists_it_as_edited(graph_with_library_system: BaseGraph):
    """A label is a field whose change redraws the card; the same batch carries the user's edit."""
    from haywire.core.access import LevelMode

    graph = graph_with_library_system
    wrapper = make_node(graph, _ADD_FLOAT)
    graph.force_validation()
    scheduler = _HeldScheduler()
    graph._validation._scheduler = scheduler
    seen: list[ValidationResult] = []
    graph.subscribe_to_validation(seen.append)

    route = edit_route(Editor(graph, MagicMock()))
    assert route.set_setting(wrapper.node.props, "label", "Mixer", minimum=LevelMode.EDIT)
    scheduler.run()

    assert seen[-1].nodes[wrapper.node_id] is ChangeReason.NODE_REDRAW_REQUESTED
    assert wrapper.node_id in seen[-1].edited_nodes
