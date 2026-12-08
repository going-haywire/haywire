"""Unit tests for the injectable validation scheduler.

The scheduler is the debounce strategy for ``ValidationManager``. These tests
pin the three behaviors the rest of the system relies on:

* the default is the legacy background ``threading.Timer`` (no behavior change
  for callers that don't inject);
* ``SyncScheduler`` validates inline, so a mark is observable immediately
  without ``force_immediate_validation`` — the determinism win for tests;
* a fresh mark cancels the pending run (the actual debounce).
"""

from __future__ import annotations

from collections.abc import Callable

from haywire.core.graph.base import BaseGraph
from haywire.core.graph.scheduler import (
    SyncScheduler,
)
from haywire.core.graph.types import ChangeReason


def test_reschedule_cancels_previous_handle():
    """A second schedule cancels the first — the debounce contract.

    Uses a recording scheduler that captures handles so we can assert the
    earlier one was cancelled when a new mark arrives before it fired.
    """

    class _RecordingHandle:
        def __init__(self) -> None:
            self.cancelled = False

        def cancel(self) -> None:
            self.cancelled = True

    class _RecordingScheduler:
        def __init__(self) -> None:
            self.handles: list[_RecordingHandle] = []
            self.fns: list[Callable[[], object]] = []

        def schedule(self, delay_seconds: float, fn: Callable[[], object]) -> _RecordingHandle:
            # Capture but do NOT run fn — we want a "pending" run to cancel.
            handle = _RecordingHandle()
            self.handles.append(handle)
            self.fns.append(fn)
            return handle

    sched = _RecordingScheduler()
    graph = BaseGraph("G", validation_scheduler=sched)

    graph._validation.mark_node_dirty("n1", ChangeReason.NODE_REDRAW_REQUESTED)
    graph._validation.mark_node_dirty("n2", ChangeReason.NODE_REDRAW_REQUESTED)

    assert len(sched.handles) == 2
    assert sched.handles[0].cancelled is True, "first pending run must be cancelled on reschedule"
    assert sched.handles[1].cancelled is False


def test_a_subgraph_adopts_its_host_s_scheduler():
    """A Subgraph must validate on the same thread as the graph hosting it.

    The two validations reach each other through the Graph-node card that
    spans them, so a definition left on the default background timer while its
    host validates inline takes the card's ``NodeWrapper._lock`` and the host's
    validation lock in the opposite order to the host. That deadlocked the
    suite roughly 1 parallel run in 13, always under load.

    Most callers build a ``SubgraphDefinition`` with no scheduler of its own
    (only the deserialization path passed one), so ``add_subgraph`` is what
    makes this hold for all of them.
    """
    from haywire.core.graph.subgraph import SubgraphDefinition

    host = BaseGraph("host", validation_scheduler=SyncScheduler())
    definition = host.add_subgraph(SubgraphDefinition(key="sg", label="G"))

    assert isinstance(definition._validation._scheduler, SyncScheduler)
