"""Several event nodes may share one event subscription (ADR 0064).

Each event node roots its own flow; one dispatch triggers every flow on the
key. Flows whose chains share a control node land in one execution group.
"""

from __future__ import annotations

import threading
from typing import Any

import pytest

from haywire.core.execution.event_source import SystemEvent, SystemEventType
from haywire.core.execution.interpreter import Interpreter
from haywire.core.graph.base import BaseGraph
from tests.conftest import make_edge, make_node


def _begin_play_cls():
    from haybale_testing.nodes.testbed.begin_play_probe import BeginPlayProbeNode

    return BeginPlayProbeNode


def _payload_cls():
    from haybale_testing.nodes.testbed.control_payload_probe import ControlPayloadProbeNode

    return ControlPayloadProbeNode


def _recording(wrapper: Any, seen: list[str], lock: threading.Lock) -> None:
    """Make ``wrapper``'s worker record ``<node_id>@<thread name>`` before it runs."""
    real_worker = wrapper.node.worker

    def worker(context):
        with lock:
            seen.append(f"{wrapper.node_id}@{threading.current_thread().name}")
        return real_worker(context)

    wrapper.node.worker = worker
    wrapper.node._executor = None


def _event_and_target(graph: BaseGraph, event_cls: Any, y: int) -> tuple:
    event = make_node(graph, event_cls.class_identity.registry_key, position=(0, y))
    target = make_node(graph, _payload_cls().class_identity.registry_key, position=(300, y))
    assert isinstance(event.node, event_cls)
    assert isinstance(target.node, _payload_cls())
    assert make_edge(graph, event.node_id, "exec", target.node_id, "exec_in").state.is_valid()
    return event, target


@pytest.mark.integration
class TestMultipleEventNodes:
    def test_two_begin_play_nodes_with_disjoint_chains_both_run(
        self, graph_with_library_system: BaseGraph, library_system
    ):
        graph = graph_with_library_system
        _, x1 = _event_and_target(graph, _begin_play_cls(), 0)
        _, x2 = _event_and_target(graph, _begin_play_cls(), 200)

        seen: list[str] = []
        lock = threading.Lock()
        _recording(x1, seen, lock)
        _recording(x2, seen, lock)

        interpreter = Interpreter()
        interpreter.load_graph(graph)
        try:
            key = SystemEvent(type=SystemEventType.BEGIN_PLAY).get_subscription_key()
            assert len(interpreter.event_subscriptions[key]) == 2
            assert len(interpreter.groups) == 2
            interpreter.start_execution()
            interpreter.wait_all(timeout=10.0)
        finally:
            interpreter.shutdown()

        assert sorted(entry.split("@")[0] for entry in seen) == sorted([x1.node_id, x2.node_id])
        assert len({entry.split("@")[1] for entry in seen}) == 2  # one runner per group
