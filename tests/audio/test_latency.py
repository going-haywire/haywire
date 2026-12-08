"""Latency that follows the load: the rate controller, the hold ticker, Device Out's rise and its status."""

from __future__ import annotations

import importlib
import sys
import time

import pytest

from haybale_audio.dsp.resample import LatencyController
from haybale_audio.io.device import DeviceOutput, LatencyRise
from haybale_audio.io.hold_watch import HoldWatch
from tests.audio.test_device_out import FakeBackend, _block, _look, _output, _playing
from tests.wait import wait_until

pytestmark = pytest.mark.unit

RATE, BLOCK = 48000, 256


@pytest.fixture
def no_watch(monkeypatch):
    """The Lines' watch looks only when a test calls ``look``, and every look comes on time."""
    monkeypatch.setattr(importlib.import_module("haybale_audio.io.lines"), "WATCH_SECONDS", 3600.0)


# -- the rate controller ----------------------------------------------------------------------


def _glide(controller: LatencyController, fill: float, seconds: float, offset: float = 0.0) -> list[float]:
    """Play ``seconds`` of blocks, the producer ``offset`` fast; return the ring's fills."""
    fills = []
    for _ in range(round(seconds * RATE / BLOCK)):
        trim = controller.update(round(fill), BLOCK / RATE)
        fill += BLOCK * (1 + offset) * (1 - trim) - BLOCK
        fills.append(fill)
    return fills


def test_a_raised_latency_glides_down_by_a_tenth_of_a_percent():
    target, margin = 1440, 480  # 30 ms, and 10 ms
    controller = LatencyController(target, RATE, margin)
    fills = _glide(controller, target + 4800, 10.0)  # 100 ms above the least
    assert controller.update(target + 4800, BLOCK / RATE) == pytest.approx(1e-3), "never more than 0.1 %"
    assert fills[0] - fills[-1] == pytest.approx(480, rel=0.05), "1 ms a second: 10 ms in 10 s"


def test_the_glide_lands_on_the_target_without_undershooting():
    target, margin = 1440, 480
    controller = LatencyController(target, RATE, margin)
    fills = _glide(controller, target + 2400, 90.0)  # 50 ms above: back within a minute
    landed = fills[round(60 * RATE / BLOCK) :]
    assert max(landed) <= target + margin, "back within a minute"
    assert min(fills) > target - 48, "no more than 1 ms below the least latency"


@pytest.mark.parametrize("offset", [200e-6, -200e-6], ids=["fast producer", "slow producer"])
def test_the_controller_absorbs_clock_drift_at_the_target(offset):
    target, margin = 1440, 480
    controller = LatencyController(target, RATE, margin)
    fills = _glide(controller, target, 180.0, offset)
    tail = fills[-round(30 * RATE / BLOCK) :]
    assert max(tail) < target + margin
    assert min(tail) > target - margin


def test_seconds_back_is_the_excess_at_a_tenth_of_a_percent():
    controller = LatencyController(1440, RATE, 480)
    assert controller.seconds_back(1440 + 2400) == pytest.approx(50.0)
    assert controller.seconds_back(1000) == 0.0
    assert controller.raised(1440 + 481)
    assert not controller.raised(1440 + 480)


# -- the hold ticker --------------------------------------------------------------------------


def test_the_hold_watch_keeps_the_holds_that_overlap_a_span():
    watch = HoldWatch()
    watch.note(10.0, 0.080)  # held from 9.92 to 10.0
    watch.note(12.0, 0.0005)  # the OS's own scheduling: not a hold
    assert watch.longest(9.95, 11.0) == pytest.approx(0.080), "overlaps the span"
    assert watch.longest(10.5, 11.0) == 0.0
    assert watch.longest(11.0, 13.0) == 0.0


def test_the_hold_watch_runs_while_it_has_a_user():
    watch = HoldWatch()
    watch.acquire()
    watch.acquire()
    watch.release()
    assert watch.running
    watch.release()
    assert not watch.running


def test_the_hold_watch_sees_the_interpreter_held():
    watch = HoldWatch()
    watch.acquire()
    switch = sys.getswitchinterval()
    try:
        time.sleep(0.01)  # the ticker runs
        sys.setswitchinterval(1.0)  # no other thread gets the interpreter while this one computes
        started = time.monotonic()
        while time.monotonic() - started < 0.08:
            pass
    finally:
        sys.setswitchinterval(switch)
    try:
        assert wait_until(lambda: watch.longest(started, started + 0.08) >= 0.05)
    finally:
        watch.release()


# -- Device Out ------------------------------------------------------------------------------


def _hold(out: DeviceOutput, seconds: float) -> None:
    """The program holds the interpreter for ``seconds``: the device plays on, then the flow catches up."""
    stream = _stream_of(out)
    owed = round(seconds * RATE / BLOCK)
    for _ in range(owed):
        stream.period(BLOCK)
    for _ in range(owed):
        out.write(_block(0.5))


def _stream_of(out: DeviceOutput):
    line = out.line
    assert line is not None
    return line._stream


def _play(out: DeviceOutput, seconds: float) -> None:
    """Play ``seconds`` in step: a block written, a period played, a look every 0.1 s."""
    stream = _stream_of(out)
    for tick in range(round(seconds * RATE / BLOCK)):
        out.write(_block(0.5))
        stream.period(BLOCK)
        if tick % 19 == 0:
            _look(out)


def test_a_hold_longer_than_the_ring_raises_the_latency_with_one_dropout(no_watch):
    out, _ = _playing(FakeBackend(), latency=0.03)
    _play(out, 1.0)
    least = out.target_frames
    assert not out.raised
    _hold(out, 0.1)
    _look(out)
    assert out.late == 1, "one dropout"
    _play(out, 0.5)
    assert out.raised, "the ring kept the catch-up"
    assert out.depth > least + 0.06 * RATE
    assert out.rise is not None
    _hold(out, 0.09)
    _play(out, 0.5)
    assert out.late == 1, "a second hold no longer plays clean"
    raised = out.depth
    _play(out, 10.0)
    assert out.depth < raised - 0.005 * RATE, "the latency glides back down"
    assert out.dropped_frames > 0, "the silence of the one dropout"
    out.close()


def test_the_rise_names_the_hold_of_the_program_or_the_graphs_delay(no_watch):
    out, _ = _playing(FakeBackend(), latency=0.03)
    _play(out, 0.5)
    out.write(_block(0.5))
    time.sleep(0.06)  # the producer's delay
    _hold(out, 0.1)
    out._lines.hold_watch.note(time.monotonic(), 0.06)
    _look(out)
    assert out.rise is not None
    assert out.rise.gap >= 0.05
    assert out.rise.held == pytest.approx(0.06)
    assert out.longest_gap >= 0.05
    out.close()


def test_a_catch_up_beyond_the_ceiling_is_named(no_watch):
    out, _ = _playing(FakeBackend(), latency=0.03)
    _play(out, 0.5)
    _hold(out, 0.8)
    _look(out)
    assert out.rise is not None
    assert out.rise.over_ceiling
    out.close()


def test_a_latency_change_while_it_plays_applies_at_once(no_watch):
    out, stream = _playing(FakeBackend(), latency=0.03)
    _play(out, 0.5)
    out.set_latency(0.1)
    assert not out.playing, "the ring starts again from empty: one dropout"
    assert out.target_frames == 4800
    while not out.playing:
        out.write(_block(0.5))
    _look(out)
    assert out.depth >= 4800
    out.set_latency(0.8)
    assert out.target_frames == 38400
    assert out.ceiling_frames > 38400, "a ring that holds it"
    while not out.playing:
        out.write(_block(0.5))
    assert stream.period(BLOCK).any(), "the new ring plays"
    out.close()


def test_a_latency_change_before_it_plays_keeps_what_is_queued(no_watch):
    out = _output(FakeBackend(), latency=0.1)
    for _ in range(6):
        out.write(_block(0.5))
    assert not out.playing
    queued = out.depth
    out.set_latency(0.03)
    assert out.target_frames == 1440
    out.write(_block(0.5))
    assert out.playing, "what was queued counts"
    assert out.depth > queued
    out.close()


# -- the status ------------------------------------------------------------------------------


def _raised(out: DeviceOutput, rise: LatencyRise) -> None:
    out.rise = rise
    out._fill = out.target_frames + 4800  # 100 ms above the least
    out._playing = True


def test_status_says_when_and_why_the_latency_rose(no_watch):
    mod = importlib.import_module("haybale_audio.nodes.device_out")
    out = _output(FakeBackend(), latency=0.035)
    out.write(_block(0.1))
    at = time.mktime((2026, 12, 8, 12, 3, 10, 0, 0, -1))
    _raised(out, LatencyRise(at, gap=0.082, held=0.080))
    assert mod.latency_text(out) == (
        "latency 140 ms (least 40): raised at 12:03:10 after the program was busy for 80 ms; "
        "back to 40 ms within 2 minutes if it doesn't happen again"
    )
    _raised(out, LatencyRise(at, gap=0.082))
    assert "after the graph delivered nothing for 82 ms" in mod.latency_text(out)
    out.close()


def test_status_names_the_ceiling_when_a_hold_was_longer(no_watch):
    mod = importlib.import_module("haybale_audio.nodes.device_out")
    out = _output(FakeBackend(), latency=0.035)
    out.write(_block(0.1))
    at = time.mktime((2026, 12, 8, 12, 3, 10, 0, 0, -1))
    _raised(out, LatencyRise(at, gap=0.8, held=0.8, over_ceiling=True))
    assert mod.latency_text(out).startswith(
        "latency 140 ms (least 40, at most 505): at 12:03:10 the program was busy for 800 ms, "
        "longer than the ring holds; back to 40 ms"
    )
    out.close()


def test_the_badge_hint_carries_the_numbers(no_watch):
    mod = importlib.import_module("haybale_audio.nodes.device_out")
    from haybale_audio.manager.dropouts import DEVICE_DRY, GRAPH_LATE

    out = _output(FakeBackend(), latency=0.035)
    out.write(_block(0.1))
    assert mod.dropout_hint(DEVICE_DRY, out) == DEVICE_DRY.hint, "no numbers before a rise"
    _raised(out, LatencyRise(0.0, gap=0.8, held=0.8, over_ceiling=True))
    assert mod.dropout_hint(DEVICE_DRY, out) == (
        f"{DEVICE_DRY.hint} Last, the program was busy for 800 ms (latency 140 ms, at most 505 ms)."
    )
    out.longest_gap = 0.35
    assert mod.dropout_hint(GRAPH_LATE, out) == f"{GRAPH_LATE.hint} Its longest delay: 350 ms."
    out.close()
