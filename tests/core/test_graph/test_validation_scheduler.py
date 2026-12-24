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
    ThreadingTimerScheduler,
    ValidationScheduler,
)
from haywire.core.graph.types import ChangeReason


def test_default_scheduler_is_threading_timer():
    """A graph built without a scheduler keeps the legacy timer behavior."""
    graph = BaseGraph("G")
    assert isinstance(graph._validation._scheduler, ThreadingTimerScheduler)


def test_sync_scheduler_validates_inline():
    """With SyncScheduler a dirty mark runs validation immediately.

    No timer, no force_immediate_validation: the subscriber fires within the
    mark_*_dirty call itself.
    """
    graph = BaseGraph("G", validation_scheduler=SyncScheduler())
    seen: list[int] = []
    graph.subscribe_to_validation(lambda result: seen.append(result.total_changes))

    # Marking a (non-existent-but-tracked) node dirty with a redraw reason is
    # enough to drive a batch; redraw reasons don't need a real wrapper.
    graph._validation.mark_node_dirty("n1", ChangeReason.NODE_REDRAW_REQUESTED)

    assert seen, "SyncScheduler should validate inline on mark"
    assert graph._validation.get_statistics()["pending_validation"] is False


def test_scheduler_protocol_is_runtime_checkable():
    """Both built-in schedulers satisfy the ValidationScheduler protocol."""
    assert isinstance(SyncScheduler(), ValidationScheduler)
    assert isinstance(ThreadingTimerScheduler(), ValidationScheduler)


def test_reschedule_cancels_previous_handle():
    """A second mark cancels the first mark's debounced run and leaves the window's cap pending (#309).

    Uses a recording scheduler that captures each handle with its delay, so the
    debounce's runs (50 ms) and the cap (250 ms) can be told apart.
    """

    class _RecordingHandle:
        def __init__(self, delay_seconds: float) -> None:
            self.delay_seconds = delay_seconds
            self.cancelled = False

        def cancel(self) -> None:
            self.cancelled = True

    class _RecordingScheduler:
        def __init__(self) -> None:
            self.handles: list[_RecordingHandle] = []

        def schedule(self, delay_seconds: float, fn: Callable[[], object]) -> _RecordingHandle:
            # Captures without running fn, so each run stays pending to be cancelled.
            handle = _RecordingHandle(delay_seconds)
            self.handles.append(handle)
            return handle

    sched = _RecordingScheduler()
    graph = BaseGraph("G", validation_scheduler=sched)

    graph._validation.mark_node_dirty("n1", ChangeReason.NODE_REDRAW_REQUESTED)
    graph._validation.mark_node_dirty("n2", ChangeReason.NODE_REDRAW_REQUESTED)

    debounces = [h for h in sched.handles if round(h.delay_seconds, 6) == 0.05]
    caps = [h for h in sched.handles if round(h.delay_seconds, 6) == 0.25]
    assert [h.cancelled for h in debounces] == [True, False], "the first pending run is cancelled"
    assert [h.cancelled for h in caps] == [False], "one cap per window, kept by a later mark"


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


def test_a_subgraph_of_a_default_graph_keeps_the_default():
    """Adopting must not force a scheduler on a host that never chose one."""
    from haywire.core.graph.subgraph import SubgraphDefinition

    host = BaseGraph("host")
    definition = host.add_subgraph(SubgraphDefinition(key="sg", label="G"))

    assert isinstance(definition._validation._scheduler, ThreadingTimerScheduler)
