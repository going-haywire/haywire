"""Setting, port-order and propagation actions, and the ``Editor`` verbs that apply them."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any, cast

import pytest

from haywire.core.graph.base import BaseGraph
from haywire.core.graph.editor import Editor
from haywire.core.graph.scheduler import ThreadingTimerScheduler
from haywire.core.graph.setting_owner import SettingOwner, setting_owner
from haywire.core.graph.types import ChangeReason
from haywire.core.types import Propagation
from haywire.core.undo.config import UndoConfig
from tests.conftest import make_edge, make_node

pytestmark = pytest.mark.integration

_ADD = "haybale-testing:node:AddFloatProbeNode"
_SETTINGS_NODE = "haybale-testing:node:SettingsProbeNode"


@pytest.fixture
def held_graph(library_system) -> Iterator[BaseGraph]:
    """A graph whose debounce never fires on its own, so a test drains it explicitly."""
    graph = BaseGraph(
        filestem="g", validation_scheduler=ThreadingTimerScheduler(), validation_delay_ms=60_000
    )
    yield graph
    graph._validation.clear()
    graph.cleanup()


@pytest.fixture
def editor(held_graph: BaseGraph, library_system) -> Editor:
    config = UndoConfig(enable_auto_grouping=False, enable_action_merging=False)
    return Editor(held_graph, library_system.get_node_factory(), undo_config=config)


def _drain(graph: BaseGraph):
    return graph._validation.force_immediate_validation()


def _drain_graph_marks(graph: BaseGraph):
    """Run the batch the debounce would: ``force_immediate_validation`` skips a graph-only mark."""
    return graph._validation._validate_batch()


def _probe_key() -> str:
    from haybale_testing.nodes.testbed.visual_probe import VisualProbeNode

    return VisualProbeNode.class_identity.registry_key


def _styled_edge(graph):
    source = make_node(graph, _probe_key(), position=(0, 0))
    sink = make_node(graph, _probe_key(), position=(300, 0))
    edge = make_edge(graph, source.node_id, "note_out", sink.node_id, "note_in")
    graph.force_validation()
    return edge


def _settings_node(graph: BaseGraph):
    wrapper = make_node(graph, _SETTINGS_NODE)
    _drain(graph)
    return wrapper, setting_owner(graph, cast(Any, wrapper.node).example)


def test_a_node_setting_write_marks_the_node(held_graph: BaseGraph, editor: Editor):
    wrapper, owner = _settings_node(held_graph)
    assert owner is not None

    assert editor.set_setting(owner, "persistent_value", 5.0) is True

    result = _drain(held_graph)
    assert result is not None
    assert result.nodes == {wrapper.node_id: ChangeReason.NODE_VALUE_CHANGED}


def test_a_graph_props_write_marks_the_graph(held_graph: BaseGraph, editor: Editor):
    _drain(held_graph)
    owner = SettingOwner(kind="graph", accessor="props")

    assert editor.set_setting(owner, "open_locked", not held_graph.props.open_locked) is True

    result = _drain_graph_marks(held_graph)
    assert result is not None
    assert result.graph is ChangeReason.GRAPH_CONTENT_CHANGED
    assert result.requires_save()


def test_writing_what_is_stored_marks_nothing(held_graph: BaseGraph, editor: Editor):
    wrapper, owner = _settings_node(held_graph)
    assert owner is not None
    assert editor.set_setting(owner, "persistent_value", 5.0) is True
    _drain(held_graph)

    assert editor.set_setting(owner, "persistent_value", 5.0) is True

    assert _drain(held_graph) is None


def test_resetting_a_field_set_to_its_default_marks(held_graph: BaseGraph, editor: Editor):
    """Only the local override changes, not the value: the stored pair still differs."""
    wrapper, owner = _settings_node(held_graph)
    assert owner is not None
    bag = wrapper.node.example
    bag.persistent_value = 5.0
    bag.persistent_value = 1.0  # the default, now set locally
    assert bag._is_locally_set("persistent_value") is True
    _drain(held_graph)

    assert editor.reset_setting(owner, "persistent_value") is True

    assert bag._is_locally_set("persistent_value") is False
    assert bag.persistent_value == 1.0
    result = _drain(held_graph)
    assert result is not None
    assert result.nodes == {wrapper.node_id: ChangeReason.NODE_VALUE_CHANGED}


def test_undo_of_a_first_write_restores_unset(held_graph: BaseGraph, editor: Editor):
    wrapper, owner = _settings_node(held_graph)
    assert owner is not None
    bag = wrapper.node.example

    assert editor.set_setting(owner, "persistent_value", 5.0) is True
    assert editor.undo() is True

    assert bag._is_locally_set("persistent_value") is False
    assert bag.persistent_value == 1.0


def test_an_unknown_field_or_owner_is_refused(held_graph: BaseGraph, editor: Editor):
    _, owner = _settings_node(held_graph)
    assert owner is not None

    assert editor.set_setting(owner, "no_such_field", 1) is False
    assert (
        editor.set_setting(SettingOwner(kind="node", accessor="example", owner_id="gone"), "x", 1) is False
    )
    assert editor.can_undo() is False


def test_a_reorder_is_one_undo_step(held_graph: BaseGraph, editor: Editor):
    wrapper = make_node(held_graph, _ADD)
    ports = wrapper.node.ports
    inlets = sorted((pid for pid, p in ports.items() if p.is_inlet()), key=lambda pid: ports[pid].order)
    assert len(inlets) >= 2

    assert editor.reorder_ports(wrapper.node_id, list(reversed(inlets))) is True
    assert sorted(inlets, key=lambda pid: ports[pid].order) == list(reversed(inlets))

    assert editor.undo() is True
    assert sorted(inlets, key=lambda pid: ports[pid].order) == inlets


def test_a_propagation_change_is_one_undo_step(held_graph: BaseGraph, editor: Editor):
    a = make_node(held_graph, _ADD, position=(0, 0))
    b = make_node(held_graph, _ADD, position=(300, 0))
    edge = make_edge(held_graph, a.node_id, "result", b.node_id, "value_a")
    held_graph.force_validation()
    assert edge.propagation is Propagation.EAGER

    assert editor.set_edge_propagation(edge.edge_id, Propagation.LAZY) is True
    assert edge.propagation is Propagation.LAZY

    assert editor.undo() is True
    assert edge.propagation is Propagation.EAGER


def test_an_edge_without_propagation_refuses_a_mode_and_records_nothing(
    held_graph: BaseGraph, editor: Editor
):
    from haybale_testing.nodes.testbed.callback_emit_probe import CallbackEmitProbeNode
    from haybale_testing.nodes.testbed.callback_event_probe import CallbackEventProbeNode

    event = make_node(held_graph, CallbackEventProbeNode.class_identity.registry_key, position=(0, 0))
    emit = make_node(held_graph, CallbackEmitProbeNode.class_identity.registry_key, position=(300, 0))
    edge = make_edge(held_graph, event.node_id, "listen_callback", emit.node_id, "edge_callback")
    held_graph.force_validation()
    assert edge.propagation is None

    assert editor.set_edge_propagation(edge.edge_id, Propagation.LAZY) is False

    assert edge.propagation is None
    assert editor.can_undo() is False
