"""haybale-example's callback listeners hand an emit's payload on to their flow (#782)."""

from __future__ import annotations

import importlib
from collections.abc import Callable
from typing import Any

import pytest

from haywire.core.execution.event_source import SystemEventType
from haywire.core.execution.interpreter import Interpreter
from tests.conftest import make_edge, make_node
from tests.wait import wait_until

pytestmark = pytest.mark.integration


def _add(graph: Any, module: str, name: str) -> Any:
    cls = getattr(importlib.import_module(module), name)
    wrapper = make_node(graph, cls.class_identity.registry_key, position=(0, 0))
    assert isinstance(wrapper.node, cls), "an unknown key yields an ErrorNode"
    return wrapper.node


def _emit_once(graph: Any, listener: Any, outlet: str, payload: float, arrived: Callable[[], bool]) -> None:
    """Begin Play runs a Callback Emit wired to ``listener``'s ``outlet``, once, with ``payload``.

    Waits until ``arrived``: ``wait_all`` can look at the listener's empty queue before the emit.
    """
    begin = _add(graph, "haybale_testing.nodes.testbed.begin_play_probe", "BeginPlayProbeNode")
    emit = _add(graph, "haybale_example.nodes.emits.callback_emit", "CallbackEmitNode")
    emit.ports["payload"].set_value(payload)
    assert make_edge(graph, begin.node_id, "exec", emit.node_id, "execute").state.is_valid()
    assert make_edge(graph, listener.node_id, outlet, emit.node_id, "edge_callback").state.is_valid()

    interpreter = Interpreter()
    interpreter.load_graph(graph)
    try:
        interpreter.start_execution()
        assert interpreter.dispatch_system_event(SystemEventType.BEGIN_PLAY) == 1
        assert wait_until(arrived), "the callback never reached the listener"
    finally:
        interpreter.shutdown()


def test_callback_event_outputs_the_value_callback_emit_sends(graph_with_library_system):
    graph = graph_with_library_system
    listener = _add(graph, "haybale_example.nodes.emits.callback_event", "CallbackEventNode")

    _emit_once(graph, listener, "listen_callback", 2.5, lambda: listener.ports["payload"].get_value() == 2.5)

    assert listener.ports["payload"].get_value() == 2.5


def test_callback_event_runs_its_flow_for_an_emit_without_a_value(graph_with_library_system):
    """A listener by name can hear an emitter of another library, whose payload has no ``value``."""
    graph = graph_with_library_system
    listener = _add(graph, "haybale_example.nodes.emits.callback_event", "CallbackEventNode")
    listener.ports["custom_callback_name"].set_value("elsewhere")
    listener.ports["custom_name"].set_value(True)  # rebuilds the subscription
    probe = _add(graph, "haybale_testing.nodes.testbed.control_payload_probe", "ControlPayloadProbeNode")
    probe.received = "not run"
    assert make_edge(graph, listener.node_id, "triggered", probe.node_id, "exec_in").state.is_valid()

    interpreter = Interpreter()
    interpreter.load_graph(graph)
    try:
        interpreter.start_execution()
        interpreter.vm.emit_callback("elsewhere", {"frame": 3})
        interpreter.wait_all(timeout=10.0)
    finally:
        interpreter.shutdown()

    assert probe.received != "not run"
