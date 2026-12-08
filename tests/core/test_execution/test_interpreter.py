"""Integration tests for Interpreter with full library system.

These tests require libraries to be loaded and are slower.
"""

from __future__ import annotations

import pytest

from haywire.core.di.config import LibrarySystemService
from haywire.core.execution.interpreter import Interpreter
from haywire.core.graph.base import BaseGraph
from tests.conftest import make_node
from tests.wait import wait_until


@pytest.mark.integration
@pytest.mark.slow
class TestInterpreter:
    """Test Interpreter with real nodes from libraries."""

    def _create_simple_graph(self, graph: BaseGraph) -> BaseGraph:
        """Create a simple graph: BeginPlay → PrintMessage

        Args:
            graph: The graph to populate

        Returns:
            The populated graph
        """
        from haybale_testing.nodes.testbed.begin_play_probe import BeginPlayProbeNode as BeginPlayEventNode
        from haybale_testing.nodes.testbed.print_probe import PrintProbeNode as PrintTerminalMessageNode

        begin_play = make_node(graph, BeginPlayEventNode.class_identity.registry_key, position=(100, 100))

        print_msg = make_node(
            graph, PrintTerminalMessageNode.class_identity.registry_key, position=(300, 100)
        )

        graph.create_edge_wrapper(begin_play.node_id, "exec", print_msg.node_id, "exec")

        return graph

    def _create_graph_with_math(self, graph: BaseGraph) -> BaseGraph:
        """Create graph: BeginPlay → PrintMessage with MathOP data flow

        Args:
            graph: The graph to populate

        Returns:
            The populated graph
        """
        from haybale_testing.nodes.testbed.add_float_probe import AddFloatProbeNode as MathOP
        from haybale_testing.nodes.testbed.begin_play_probe import BeginPlayProbeNode as BeginPlayEventNode
        from haybale_testing.nodes.testbed.print_probe import PrintProbeNode as PrintTerminalMessageNode

        begin_play = make_node(graph, BeginPlayEventNode.class_identity.registry_key, position=(100, 100))

        print_msg = make_node(
            graph, PrintTerminalMessageNode.class_identity.registry_key, position=(300, 100)
        )

        math_op = make_node(graph, MathOP.class_identity.registry_key, position=(200, 100))

        graph.create_edge_wrapper(begin_play.node_id, "exec", print_msg.node_id, "exec")
        graph.create_edge_wrapper(begin_play.node_id, "timestamp", math_op.node_id, "value_a")
        graph.create_edge_wrapper(math_op.node_id, "result", print_msg.node_id, "message")

        return graph

    # ------------------------------------------------------------------
    # Shutdown protocol end-to-end smoke tests: stopping a graph with
    # running TickEmit producer threads must return (not hang) in both the
    # no-Shutdown-node and graceful-Shutdown-wired cases.
    #
    # NOTE: the deterministic regression for the underlying deadlock lives
    # in test_flow_queue_wait.py (wait_for_completion timeout contract).
    # These integration tests exercise the full stop_execution protocol but
    # cannot reliably reproduce the hang on their own, because an idle Tick
    # flow drains faster than the emitter produces.
    # ------------------------------------------------------------------

    def _build_two_tick_emitters(self, graph: BaseGraph, with_shutdown: bool) -> BaseGraph:
        """Two BeginPlay→TickEmit→Tick chains; optionally wire Shutdown→stop.

        Mirrors the user's reproduction graph: two independent TickEmit
        producers, each emitting callbacks into its own Tick event flow. When
        ``with_shutdown`` is True a single Shutdown node drives both emitters'
        ``stop`` inlets (the graceful path).
        """
        # These two shutdown-hang tests deliberately use the REAL haybale_core
        # nodes (not haybale_testing equivalents): they are regression guards
        # for a deadlock in TickEmitNode's threaded emitter / ShutdownEventNode's
        # graceful-stop protocol. The guard must watch the production node, so
        # this is the rule's "tests specifically of another library's
        # components" exemption — do not migrate to testbed copies.
        from haybale_core.nodes.emits.tick_emit import TickEmitNode
        from haybale_core.nodes.events.begin_play_event import BeginPlayEventNode
        from haybale_core.nodes.events.shutdown_event import ShutdownEventNode
        from haybale_core.nodes.events.tick_event import TickEventNode

        begin = make_node(graph, BeginPlayEventNode.class_identity.registry_key, position=(0, 0))
        shutdown = (
            make_node(graph, ShutdownEventNode.class_identity.registry_key, position=(0, 200))
            if with_shutdown
            else None
        )

        for i in range(2):
            emit = make_node(graph, TickEmitNode.class_identity.registry_key, position=(200, i * 300))
            tick = make_node(graph, TickEventNode.class_identity.registry_key, position=(400, i * 300))
            # Tick listener feeds the emitter's pooled callback inlet.
            graph.create_edge_wrapper(tick.node_id, "listen_callback", emit.node_id, "callback_names")
            # BeginPlay starts each emitter.
            graph.create_edge_wrapper(begin.node_id, "exec", emit.node_id, "start")
            # Shutdown stops each emitter (graceful path).
            if shutdown is not None:
                graph.create_edge_wrapper(shutdown.node_id, "exec", emit.node_id, "stop")

        return graph

    @staticmethod
    def _tick_flows(interpreter: Interpreter) -> list:
        return [
            flow
            for key, flows in interpreter.event_subscriptions.items()
            if not key.startswith("system:")
            for flow in flows
        ]

    def _wait_for_ticks(self, interpreter: Interpreter) -> None:
        """Wait until an emitter feeds its Tick flow, so stop meets a running producer."""
        tick_flows = self._tick_flows(interpreter)
        assert len(tick_flows) == 2
        ticking = wait_until(lambda: any(flow.queue.snapshot().frames > 0 for flow in tick_flows))
        if not ticking:
            interpreter.shutdown()  # stops the emitter threads, which would outlive the test
        assert ticking

    def _stop_must_not_hang(self, interpreter: Interpreter, ceiling: float = 30.0) -> float:
        """Run stop_execution on a watchdog; fail if it exceeds ``ceiling``."""
        import threading
        import time as _time

        done = threading.Event()
        start = _time.monotonic()

        def _stop():
            interpreter.stop_execution()
            done.set()

        worker = threading.Thread(target=_stop, daemon=True)
        worker.start()
        if not done.wait(timeout=ceiling):
            raise AssertionError(
                f"stop_execution did not return within {ceiling}s — shutdown hang regression"
            )
        return _time.monotonic() - start

    def test_stop_with_tick_emitters_no_shutdown_node(
        self, graph_with_library_system: BaseGraph, library_system: LibrarySystemService
    ):
        """Two running TickEmit producers, no Shutdown node: stop must not hang.

        This is the original reported bug. Without a Shutdown flow there is no
        graceful path, so stop skips the grace period and force-tears-down
        immediately; on_shutdown is the last-resort thread kill.
        """
        graph = self._build_two_tick_emitters(graph_with_library_system, with_shutdown=False)

        interpreter = Interpreter()
        interpreter.load_graph(graph)
        interpreter.start_execution()
        self._wait_for_ticks(interpreter)

        # No graceful path => no grace period: stop never waits on a producer-fed flow.
        waited_on: list = []

        def recording(flow, wait):
            def wait_for_completion(*args, **kwargs):
                waited_on.append(flow.flow_id)
                return wait(*args, **kwargs)

            return wait_for_completion

        for flow in self._tick_flows(interpreter):
            flow.queue.wait_for_completion = recording(flow, flow.queue.wait_for_completion)

        self._stop_must_not_hang(interpreter)
        assert waited_on == []
        assert not interpreter.is_executing
