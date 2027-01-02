"""A graph's batch waits for its marks to pause, but never longer than five debounce periods.

Each mark restarts the 50 ms debounce; the first mark of a window also arms a cap 250 ms
later, so a node that asks for a redraw every frame (a warning whose text carries a counter)
no longer postpones every batch of its graph until it stops (#309). Driven on a simulated
clock, the edge of the process (CS-V3), so the tests depend on order, not on the machine's
speed.

The debounce and the cap are the ``ValidationManager``'s own (its docstring: "Each graph's
manager keeps its own window"), so each test drives a manager of its own through its public
``mark_node_dirty`` and ``subscribe``. The expected times come from
``docs/architecture/graph/graph-arch.md`` (*Parts*: the 50 ms debounce, the 250 ms cap, a
window per graph) and from the marks each test sets up.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator

import pytest

from haywire.core.graph.base import BaseGraph
from haywire.core.graph.scheduler import ScheduleHandle
from haywire.core.graph.types import ChangeReason, ValidationResult
from haywire.core.graph.validation import ValidationManager

pytestmark = pytest.mark.unit

_FRAME_S = 0.03
"""A mark every 30 ms, faster than the default 50 ms debounce."""

_DEBOUNCE_S = 0.05
_CAP_S = 0.25
"""The owner's cap for #309: five debounce periods after the first mark of a window."""


class _Call:
    """One scheduled call: when it is due, and whether it was cancelled."""

    def __init__(self, at: float, fn: Callable[[], object]) -> None:
        self.at = at
        self.fn = fn
        self.cancelled = False

    def cancel(self) -> None:
        self.cancelled = True


class _ClockScheduler:
    """Runs each scheduled call at its due time on a simulated clock; a cancel drops it."""

    def __init__(self) -> None:
        self.now = 0.0
        self._calls: list[_Call] = []

    def schedule(self, delay_seconds: float, fn: Callable[[], object]) -> ScheduleHandle:
        call = _Call(self.now + delay_seconds, fn)
        self._calls.append(call)
        return call

    def advance_to(self, time_s: float) -> None:
        """Run every call due by ``time_s`` in order of its due time, the clock at that time."""
        while True:
            due = [call for call in self._calls if not call.cancelled and call.at <= time_s]
            if not due:
                break
            call = min(due, key=lambda c: c.at)
            self._calls.remove(call)
            self.now = call.at
            call.fn()
        self.now = time_s


class _Recorder:
    """Subscribes to a manager's batches and keeps each one with the simulated time it ran at."""

    def __init__(self, manager: ValidationManager, clock: _ClockScheduler) -> None:
        self.batches: list[tuple[float, ValidationResult]] = []
        manager.subscribe(lambda result: self.batches.append((clock.now, result)))

    @property
    def times(self) -> list[float]:
        return [at for at, _ in self.batches]


@pytest.fixture
def manager_on() -> Iterator[Callable[[_ClockScheduler], ValidationManager]]:
    """Build a ``ValidationManager`` on the clock, over a graph of its own released after the test."""
    graphs: list[BaseGraph] = []

    def build(clock: _ClockScheduler) -> ValidationManager:
        graph = BaseGraph(f"G{len(graphs)}", validation_scheduler=clock)
        graphs.append(graph)
        return ValidationManager(graph, scheduler=clock)

    yield build
    for graph in graphs:
        graph.cleanup()


def _mark(
    manager: ValidationManager, node_id: str, reason: ChangeReason = ChangeReason.NODE_REDRAW_REQUESTED
) -> None:
    manager.mark_node_dirty(node_id, reason)


def _frames(start_s: float, end_s: float) -> list[float]:
    """The times of a mark every frame from ``start_s`` up to ``end_s``, both included."""
    count = round((end_s - start_s) / _FRAME_S)
    return [start_s + i * _FRAME_S for i in range(count + 1)]


def test_a_stream_of_marks_does_not_postpone_the_batch_forever(manager_on):
    """An edit followed by a redraw every frame validates at the cap, 250 ms after the edit (#309)."""
    clock = _ClockScheduler()
    manager = manager_on(clock)
    recorder = _Recorder(manager, clock)

    _mark(manager, "edited", ChangeReason.NODE_VALUE_CHANGED)
    for at in _frames(0.0, 0.24):
        clock.advance_to(at)
        _mark(manager, "flapping")
    clock.advance_to(_CAP_S - 0.001)
    assert recorder.batches == [], "ran before the cap"

    clock.advance_to(_CAP_S)

    assert recorder.times == pytest.approx([_CAP_S])
    assert set(recorder.batches[0][1].nodes) == {"edited", "flapping"}


def test_a_short_burst_still_waits_for_quiet(manager_on):
    """A burst shorter than the cap runs once, 50 ms after its last mark: the debounce isn't a fixed tick."""
    clock = _ClockScheduler()
    manager = manager_on(clock)
    recorder = _Recorder(manager, clock)

    burst = _frames(0.0, 0.09)
    for i, at in enumerate(burst):
        clock.advance_to(at)
        _mark(manager, f"n{i}")
    last = burst[-1]
    clock.advance_to(last + _DEBOUNCE_S - 0.001)
    assert recorder.batches == [], "ran before the marks paused"

    clock.advance_to(1.0)

    assert recorder.times == pytest.approx([last + _DEBOUNCE_S])
    assert len(recorder.batches[0][1].nodes) == len(burst)


def test_a_mark_after_a_capped_batch_opens_a_new_window(manager_on):
    """A 0.9 s stream runs a batch at each window's cap, and its last marks 50 ms after it stops.

    The first window opens at 0 s and caps at 0.25 s; the next mark, at 0.27 s, opens one that
    caps at 0.52 s, then 0.54 s caps at 0.79 s; the window opened at 0.81 s is still under its cap
    when the last mark, at 0.87 s, pauses, so it runs at 0.92 s.
    """
    clock = _ClockScheduler()
    manager = manager_on(clock)
    recorder = _Recorder(manager, clock)

    for at in _frames(0.0, 0.87):
        clock.advance_to(at)
        _mark(manager, "flapping")
    clock.advance_to(2.0)

    assert recorder.times == pytest.approx([0.25, 0.52, 0.79, 0.92])
    assert all(set(result.nodes) == {"flapping"} for _, result in recorder.batches)


def test_each_graph_keeps_its_own_window(manager_on):
    """A stream on one graph neither postpones nor hurries another graph's batch on the same scheduler.

    A streams from 0 s and caps at 0.25 s although B is still marking; B streams from 0.15 s and
    caps at 0.40 s although A's batch ran earlier.
    """
    clock = _ClockScheduler()
    a = manager_on(clock)
    b = manager_on(clock)
    a_batches = _Recorder(a, clock)
    b_batches = _Recorder(b, clock)

    for i, at in enumerate(_frames(0.0, 0.39)):
        clock.advance_to(at)
        _mark(a, "a")
        if i >= 5:  # from 0.15 s
            _mark(b, "b")
    clock.advance_to(0.41)

    assert a_batches.times == pytest.approx([0.25])
    assert b_batches.times == pytest.approx([0.40])
