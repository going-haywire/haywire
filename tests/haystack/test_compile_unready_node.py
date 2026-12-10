"""A node that is not ready for assembly fails the compile like any other reason (#388).

``GraphEntry.start_execution()`` is what the play button and autorestart call; both report
a failed ``CompileResult``, so an unready node must arrive as one, not as an exception.
"""

from __future__ import annotations

import pytest

from haywire.core.graph.base import BaseGraph
from haywire.core.graph.editor import Editor
from tests.conftest import make_edge, make_node

pytestmark = pytest.mark.integration


def _unready(self):
    return False, "missing its device"


def _raising(self):
    raise LookupError("no device")


@pytest.mark.parametrize("on_assembly", [_unready, _raising], ids=["reports-unready", "raises"])
def test_an_unready_node_fails_the_compile_and_starts_nothing(
    graph_with_library_system: BaseGraph, library_system, monkeypatch, on_assembly
):
    from haybale_haystack.graph_entry import GraphEntry
    from haybale_testing.nodes.testbed.begin_play_probe import BeginPlayProbeNode
    from haybale_testing.nodes.testbed.control_payload_probe import ControlPayloadProbeNode

    graph = graph_with_library_system
    begin = make_node(graph, BeginPlayProbeNode.class_identity.registry_key, position=(0, 0))
    x = make_node(graph, ControlPayloadProbeNode.class_identity.registry_key, position=(300, 0))
    assert make_edge(graph, begin.node_id, "exec", x.node_id, "exec_in").state.is_valid()
    entry = GraphEntry(graph=graph, editor=Editor(graph, library_system.get_node_factory()))
    # The graph compiles until the node turns unready; the next compile replaces this one.
    assert entry.compile().ok

    monkeypatch.setattr(ControlPayloadProbeNode, "on_assembly", on_assembly)
    result = entry.start_execution()

    assert not result.ok
    assert x.node_id in (result.error or "")
    assert entry.interpreter is None
    assert not entry.is_executing
