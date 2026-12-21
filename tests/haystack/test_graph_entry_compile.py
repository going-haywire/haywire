"""Compiling and starting a graph: what it refuses, and what it leaves alone.

The graphs are real, in the session's haystack (``conftest.py``). What a compile on its own
leaves running, and a node that is not ready, have files of their own
(``test_compile_leaves_nothing_running.py``, ``test_compile_unready_node.py``).
"""

from __future__ import annotations

import threading

import pytest

from tests.haystack.real_haystack import ADD, BEGIN_PLAY, make_runnable
from tests.wait import wait_until

pytestmark = pytest.mark.integration

_SINK = "haybale-testing:node:BenchSinkNode"


def test_a_graph_that_cannot_be_assembled_does_not_start_and_says_why(haystack):
    """Data nodes that feed each other in a circle have no order to run in."""
    entry = haystack.create_new()
    begin = entry.editor.create_wrapper(BEGIN_PLAY, position=(0.0, 0.0))
    sink = entry.editor.create_wrapper(_SINK, position=(300.0, 0.0))
    first = entry.editor.create_wrapper(ADD, position=(0.0, 300.0))
    second = entry.editor.create_wrapper(ADD, position=(150.0, 300.0))
    assert entry.editor.create_edge(begin.node_id, "exec", sink.node_id, "exec_in")
    assert entry.editor.create_edge(second.node_id, "result", sink.node_id, "x")
    assert entry.editor.create_edge(first.node_id, "result", second.node_id, "value_a")
    assert entry.editor.create_edge(second.node_id, "result", first.node_id, "value_a")
    entry.graph.force_validation()

    result = haystack.start_execution(entry)

    assert result.ok is False
    assert result.error, "the row's notice shows the reason"
    assert entry.interpreter is None
    assert entry.is_executing is False


@pytest.mark.parametrize("again", ["start_execution", "compile"])
def test_starting_or_compiling_a_running_graph_leaves_its_run_alone(haystack, again):
    entry = haystack.create_new()
    make_runnable(entry)
    assert haystack.start_execution(entry).ok
    run = entry.interpreter
    try:
        assert getattr(entry, again)().ok is True

        assert entry.interpreter is run
        assert entry.is_executing is True
    finally:
        haystack.stop_execution(entry)


def test_starting_a_graph_never_compiled_starts_nothing(haystack):
    entry = haystack.create_new()
    make_runnable(entry)

    entry.start()

    assert entry.is_executing is False


def test_a_graph_whose_last_run_is_stuck_in_a_node_does_not_start_until_it_returns(haystack, monkeypatch):
    """Python cannot end a stuck thread, so a second run would share its nodes with it (ADR 0064 D11)."""
    from haybale_testing.nodes.testbed.control_payload_probe import ControlPayloadProbeNode
    from haywire.core.execution.execution_group import ExecutionGroup

    inside, gate = threading.Event(), threading.Event()

    def stuck(self, context):
        inside.set()
        gate.wait(30.0)

    stop = ExecutionGroup.stop
    # The stop gives a runner 2 s and its kill 2 s more. This one cannot return before the gate
    # opens, so a shorter wait has the same outcome.
    monkeypatch.setattr(ExecutionGroup, "stop", lambda group, _timeout_s: stop(group, 0.01, 0.01))
    monkeypatch.setattr(ControlPayloadProbeNode, "worker", stuck)
    entry = haystack.create_new()
    make_runnable(entry)
    assert haystack.start_execution(entry).ok
    try:
        assert inside.wait(10.0)
        haystack.stop_execution(entry)
        assert entry.is_executing is False

        refused = haystack.start_execution(entry)

        assert refused.ok is False
        assert entry.display_name in (refused.error or "")
        assert entry.is_executing is False
    finally:
        gate.set()

    try:
        assert wait_until(lambda: haystack.start_execution(entry).ok), (
            "the graph starts once the node returns"
        )
    finally:
        haystack.stop_execution(entry)
