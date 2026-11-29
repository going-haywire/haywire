"""A graph's batch runs while marks keep arriving faster than its debounce.

Each mark restarts the debounce and nothing caps the wait, so a node that asks for
a redraw every frame (a warning whose text carries a counter) postpones every
batch of its graph, other nodes' edits included, until it stops. Driven on a
simulated clock, so the test depends on order, not on the machine's speed.
"""

from __future__ import annotations

from collections.abc import Callable

import pytest

from haywire.core.graph.base import BaseGraph
from haywire.core.graph.scheduler import ScheduleHandle
from haywire.core.graph.types import ChangeReason, ValidationResult

pytestmark = pytest.mark.unit

_FRAME_S = 0.03
"""A mark every 30 ms, faster than the default 50 ms debounce."""


class _Call:
    """One scheduled call: when it is due, and whether it was cancelled."""

    def __init__(self, at: float, fn: Callable[[], object]) -> None:
        self.at = at
        self.fn = fn
        self.cancelled = False

    def cancel(self) -> None:
        self.cancelled = True


class _ClockScheduler:
    """Runs each scheduled call once the simulated clock passes its time; a cancel drops it."""

    def __init__(self) -> None:
        self.now = 0.0
        self._calls: list[_Call] = []

    def schedule(self, delay_seconds: float, fn: Callable[[], object]) -> ScheduleHandle:
        call = _Call(self.now + delay_seconds, fn)
        self._calls.append(call)
        return call

    def advance(self, seconds: float) -> None:
        self.now += seconds
        due = [call for call in self._calls if call.at <= self.now]
        self._calls = [call for call in self._calls if call.at > self.now]
        for call in due:
            if not call.cancelled:
                call.fn()


@pytest.mark.xfail(strict=True, reason="#309: each mark restarts the debounce and nothing caps the wait")
def test_a_stream_of_marks_does_not_postpone_the_batch_forever():
    scheduler = _ClockScheduler()
    graph = BaseGraph("G", validation_scheduler=scheduler)
    seen: list[ValidationResult] = []
    graph.subscribe_to_validation(seen.append)

    graph._validation.mark_node_dirty("edited", ChangeReason.NODE_VALUE_CHANGED)
    for _frame in range(30):  # 0.9 s of a node redrawing every frame
        graph._validation.mark_node_dirty("flapping", ChangeReason.NODE_REDRAW_REQUESTED)
        scheduler.advance(_FRAME_S)

    assert any("edited" in result.nodes for result in seen), "the edit waited for the stream to stop"


def test_the_batch_runs_once_the_stream_stops():
    scheduler = _ClockScheduler()
    graph = BaseGraph("G", validation_scheduler=scheduler)
    seen: list[ValidationResult] = []
    graph.subscribe_to_validation(seen.append)

    graph._validation.mark_node_dirty("edited", ChangeReason.NODE_VALUE_CHANGED)
    for _frame in range(30):
        graph._validation.mark_node_dirty("flapping", ChangeReason.NODE_REDRAW_REQUESTED)
        scheduler.advance(_FRAME_S)
    scheduler.advance(0.1)

    assert len(seen) == 1
    assert set(seen[0].nodes) == {"edited", "flapping"}
