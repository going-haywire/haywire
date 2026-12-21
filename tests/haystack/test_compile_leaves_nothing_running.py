"""A compile on its own leaves nothing running (#228).

``GraphEntry.compile()`` (Farmhand's ``compile_graph``) assembles the graph without
starting it: no node is retained, so ``on_startup`` and ``on_shutdown`` fire exactly as they
would without the compile.
"""

from __future__ import annotations

from collections import Counter

import pytest

from tests.haystack.real_haystack import make_runnable

pytestmark = pytest.mark.integration


@pytest.fixture
def hooks(monkeypatch) -> tuple[Counter[str], Counter[str]]:
    """How often each probe node's ``on_startup`` and ``on_shutdown`` ran, by node id."""
    from haybale_testing.nodes.testbed.begin_play_probe import BeginPlayProbeNode
    from haybale_testing.nodes.testbed.control_payload_probe import ControlPayloadProbeNode

    started: Counter[str] = Counter()
    shut_down: Counter[str] = Counter()
    # Override detection looks the hook up on the class, so patch the class.
    for cls in (BeginPlayProbeNode, ControlPayloadProbeNode):
        monkeypatch.setattr(cls, "on_startup", lambda self, ctx: started.update([self.node_id]))
        monkeypatch.setattr(cls, "on_shutdown", lambda self, ctx: shut_down.update([self.node_id]))
    return started, shut_down


def test_compile_alone_starts_no_node(haystack, hooks):
    started, shut_down = hooks
    entry = haystack.create_new()
    make_runnable(entry)

    assert entry.compile().ok

    assert entry.is_executing is False
    entry.interpreter.shutdown()  # waits for any runner, so a node started late has started by now
    assert not started
    assert not shut_down


def test_compile_then_start_and_stop_runs_each_lifecycle_once(haystack, hooks):
    started, shut_down = hooks
    entry = haystack.create_new()
    node_ids = make_runnable(entry)
    assert entry.compile().ok
    compiled = entry.interpreter

    assert haystack.start_execution(entry).ok
    try:
        assert entry.is_executing is True
        assert entry.interpreter is not compiled
        assert compiled.current_graph is None, "the replaced interpreter let go of the graph"
    finally:
        haystack.stop_execution(entry)

    assert started == Counter(node_ids)
    assert shut_down == Counter(node_ids)
