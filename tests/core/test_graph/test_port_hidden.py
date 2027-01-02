"""Hiding a port's row on its node card: undoable, saved, and an edge keeps its pin.

The expected values come from ``docs/guides/ports.md`` (*Hiding a port*: the row leaves the
card, each hide is one undo step, a port with an edge keeps a pin near the node title, a
promoted port has no eye), ``ChangeReason.NODE_LAYOUT_CHANGED`` ("A node's persisted
arrangement changed") and ``Editor.set_port_hidden``. The graph's clock is held
(``HeldScheduler``): a hide's marks wait for the batch ``force_validation`` runs.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from haywire.core.graph.base import BaseGraph
from haywire.core.graph.editor import Editor
from haywire.core.graph.scheduler import SyncScheduler
from haywire.core.graph.types import ChangeReason, ValidationResult
from haywire.core.undo.config import UndoConfig
from tests.conftest import make_edge, make_node
from tests.core.test_graph.graph_setup import HeldScheduler

pytestmark = pytest.mark.integration

_ADD = "haybale-testing:node:AddFloatProbeNode"
#: Its progress bar is a promoted setting (a card row).
_FOR_EACH_FILE = "haybale-core:node:ForEachFileNode"


@pytest.fixture
def held_graph(own_ambient_di) -> Iterator[BaseGraph]:
    graph = BaseGraph(filestem="g", validation_scheduler=HeldScheduler())
    yield graph
    graph.cleanup()


@pytest.fixture
def editor(held_graph: BaseGraph, library_system) -> Editor:
    config = UndoConfig(enable_auto_grouping=False, enable_action_merging=False)
    return Editor(held_graph, library_system.get_node_factory(), undo_config=config)


def test_a_hidden_port_leaves_the_card(held_graph: BaseGraph, editor: Editor):
    node = make_node(held_graph, _ADD).node
    assert editor.set_port_hidden(node.node_id, "value_a", True) is True
    assert "value_a" not in {p.id for p in node.get_visible_ports()}
    assert node.get_hidden_connected_ports(is_inlet=False) == []


def test_hiding_is_one_undo_step_and_marks_the_layout(held_graph: BaseGraph, editor: Editor):
    wrapper = make_node(held_graph, _ADD)
    held_graph.force_validation()
    seen: list[ValidationResult] = []
    held_graph.subscribe_to_validation(seen.append)

    editor.set_port_hidden(wrapper.node_id, "value_a", True)
    held_graph.force_validation()

    (result,) = seen
    assert result.nodes == {wrapper.node_id: ChangeReason.NODE_LAYOUT_CHANGED}

    editor.undo()
    assert wrapper.node.ports["value_a"].hidden is False
    editor.redo()
    assert wrapper.node.ports["value_a"].hidden is True


def test_a_hidden_linked_port_keeps_its_pin_near_the_title(held_graph: BaseGraph, editor: Editor):
    source = make_node(held_graph, _ADD)
    sink = make_node(held_graph, _ADD)
    make_edge(held_graph, source.node_id, "result", sink.node_id, "value_a")

    editor.set_port_hidden(sink.node_id, "value_a", True)

    assert [p.id for p in sink.node.get_hidden_connected_ports(is_inlet=False)] == ["value_a"]


def test_the_choice_is_saved_with_the_node(held_graph: BaseGraph, editor: Editor):
    wrapper = make_node(held_graph, _ADD)
    editor.set_port_hidden(wrapper.node_id, "value_a", True)

    reloaded = BaseGraph("Reloaded", validation_scheduler=SyncScheduler())
    try:
        assert reloaded.load_from_dict(held_graph.to_dict()) is True
        copy = reloaded.get_node_wrapper(wrapper.node_id)
        assert copy is not None
        assert copy.node.ports["value_a"].hidden is True
        assert copy.node.ports["value_b"].hidden is False
    finally:
        reloaded.cleanup()


def test_unchanged_unknown_and_promoted_ports_are_refused(held_graph: BaseGraph, editor: Editor):
    node = make_node(held_graph, _ADD).node
    loop = make_node(held_graph, _FOR_EACH_FILE).node

    assert editor.set_port_hidden(node.node_id, "value_a", False) is False
    assert editor.set_port_hidden(node.node_id, "nope", True) is False
    assert editor.set_port_hidden(loop.node_id, "progress.main", True) is False
    assert loop.ports["progress.main"].hidden is False
    assert editor.can_undo() is False
