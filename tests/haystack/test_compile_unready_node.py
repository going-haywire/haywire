"""A node that is not ready for assembly fails the compile like any other reason (#388).

``GraphEntry.start_execution()`` is what the play button and autorestart call; both report
a failed ``CompileResult``, so an unready node must arrive as one, not as an exception.
"""

from __future__ import annotations

import pytest

from tests.haystack.real_haystack import make_runnable

pytestmark = pytest.mark.integration


def _unready(self):
    return False, "missing its device"


def _raising(self):
    raise LookupError("no device")


@pytest.mark.parametrize("on_assembly", [_unready, _raising], ids=["reports-unready", "raises"])
def test_an_unready_node_fails_the_compile_and_starts_nothing(haystack, monkeypatch, on_assembly):
    from haybale_testing.nodes.testbed.control_payload_probe import ControlPayloadProbeNode

    entry = haystack.create_new()
    _begin, probe = make_runnable(entry)
    # The graph compiles until the node turns unready; the next compile replaces this one.
    assert entry.compile().ok

    monkeypatch.setattr(ControlPayloadProbeNode, "on_assembly", on_assembly)
    result = entry.start_execution()

    assert not result.ok
    assert probe in (result.error or "")
    assert entry.interpreter is None
    assert not entry.is_executing
