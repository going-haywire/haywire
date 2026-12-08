"""AUDIO_EXEC: an EXEC that audio flows drive standard control nodes with, and the reverse refused."""

from __future__ import annotations

import importlib
from typing import Any

import pytest

from haybale_audio.types.audio_exec import AUDIO_EXEC
from haywire.barn.builtin.types import EXEC
from haywire.core.adapter.factory import AdapterFactory
from haywire.core.adapter.registry import AdapterRegistry
from tests.conftest import make_edge, make_node

pytestmark = pytest.mark.unit


def _chain(source: type, sink: type) -> tuple[object, str | None]:
    return AdapterFactory(AdapterRegistry()).create_chain(source, sink, "edge")


def test_an_audio_flow_can_drive_a_standard_control_node():
    chain, error = _chain(AUDIO_EXEC, EXEC)
    assert (chain is not None, error) == (True, None)


def test_a_standard_control_node_cannot_drive_an_audio_flow():
    chain, error = _chain(EXEC, AUDIO_EXEC)
    assert chain is None
    assert error is not None
    assert "EXEC" in error


# --- the table, through real nodes and real edge validation ----------------------------------------


def _audio(graph: Any, module: str, name: str):
    cls = getattr(importlib.import_module(f"haybale_audio.nodes.{module}"), name)
    return make_node(graph, cls.class_identity.registry_key, position=(0, 0))


def _testing(graph: Any, module: str, name: str):
    cls = getattr(importlib.import_module(f"haybale_testing.nodes.testbed.{module}"), name)
    return make_node(graph, cls.class_identity.registry_key, position=(0, 0))


@pytest.mark.integration
def test_a_node_after_the_exit_cannot_re_enter_the_audio_flow(graph_with_library_system):
    g = graph_with_library_system
    event = _audio(g, "audio_event", "AudioEventNode")
    sink = _testing(g, "print_probe", "PrintProbeNode")
    recorder = _audio(g, "recorder", "RecorderNode")
    assert make_edge(g, event.node_id, "block_ready", sink.node_id, "exec").state.is_valid()
    assert not make_edge(g, sink.node_id, "done", recorder.node_id, "write").state.is_valid()


@pytest.mark.integration
def test_a_group_boundary_slot_dragged_onto_an_audio_pin_becomes_an_audio_pin(graph_with_library_system):
    from haybale_audio.nodes.recorder import RecorderNode
    from haywire.barn.builtin.nodes.subgraph_io import SubgraphInputNode
    from haywire.barn.builtin.types import ADD
    from haywire.core.graph.scheduler import SyncScheduler
    from haywire.core.graph.subgraph import SubgraphDefinition

    definition = graph_with_library_system.add_subgraph(
        SubgraphDefinition(key="sg_audio", label="Group", validation_scheduler=SyncScheduler())
    )
    boundary = definition.create_node_wrapper(SubgraphInputNode.class_identity.registry_key)
    interior = definition.create_node_wrapper(RecorderNode.class_identity.registry_key)
    assert boundary is not None
    assert interior is not None
    slot = next(p for p in boundary.node.get_all_ports() if p.type_cls and issubclass(p.type_cls, ADD))

    definition.create_edge_wrapper(boundary.node_id, slot.id, interior.node_id, "write")
    definition.force_validation()

    assert boundary.node.ports[slot.id].type_cls is AUDIO_EXEC
