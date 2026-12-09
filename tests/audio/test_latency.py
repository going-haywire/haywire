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
    """The Lines' watch looks only when a test calls ``look``, every look on time; no start-up skip."""
    monkeypatch.setattr(importlib.import_module("haybale_audio.io.lines"), "WATCH_SECONDS", 3600.0)
    monkeypatch.setattr(importlib.import_module("haybale_audio.io.device"), "START_SECONDS", 0.0)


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
    target = 1440  # 30 ms
    controller = LatencyController(target, RATE)
    fills = _glide(controller, target + 4800, 10.0)  # 100 ms above the least
    assert controller.update(target + 4800, BLOCK / RATE) == pytest.approx(1e-3), "never more than 0.1 %"
    assert fills[0] - fills[-1] == pytest.approx(480, rel=0.05), "1 ms a second: 10 ms in 10 s"


def test_the_glide_lands_on_the_target_without_undershooting():
    target = 1440
    controller = LatencyController(target, RATE)
    fills = _glide(controller, target + 2400, 90.0)  # 50 ms above: back within a minute
    landed = fills[round(60 * RATE / BLOCK) :]
    assert max(landed) <= target + 480, "within 10 ms of the target within a minute"
    assert min(fills) > target - 48, "no more than 1 ms below the least latency"


@pytest.mark.parametrize("offset", [500e-6, -500e-6], ids=["fast producer", "slow producer"])
def test_the_controller_absorbs_clock_drift_at_the_target(offset):
    target = 1440
    controller = LatencyController(target, RATE)
    fills = _glide(controller, target, 300.0, offset)
    assert max(abs(fill - target) for fill in fills) < 240, "within 5 ms"
    tail = fills[-round(30 * RATE / BLOCK) :]
    assert max(abs(fill - target) for fill in tail) < 96, "within 2 ms after five minutes"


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
    time.sleep(seconds)  # the producer's delay, as the writer measures it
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


def test_a_hold_longer_than_the_ring_raises_the_latency_with_one_dropout(no_watch, monkeypatch):
    out, _ = _playing(FakeBackend(), latency=0.03)
    _play(out, 1.0)
    least = out.target_frames
    assert not out.raised
    _hold(out, 0.1)
    _look(out)
    assert out.late == 1, "one dropout"
    _play(out, 0.5)
    assert out.raised, "the ring kept the catch-up"
    assert out.depth > 0.1 * RATE, "the hold, and the floor in front of it"
    assert out.rise is not None
    for _ in range(3):
        _hold(out, 0.1)
        _play(out, 0.5)
    assert out.late == 1, "holds as long play clean"
    assert out.raised, "held up while the holds come again"
    monkeypatch.setattr(importlib.import_module("haybale_audio.io.device"), "HOLD_MEMORY_SECONDS", 0.0)
    raised = out.depth
    _play(out, 10.0)
    assert out.depth < raised - 0.005 * RATE, "once they stop, the latency glides back down"
    assert out.depth > least, "towards its least"
    out.close()


def test_seconds_back_waits_for_the_holds_to_stop_and_then_glides(no_watch):
    out, _ = _playing(FakeBackend(), latency=0.03)
    _play(out, 0.5)
    _hold(out, 0.1)
    _play(out, 0.5)
    excess = (out.depth - out.target_frames) / RATE
    assert out.seconds_back == pytest.approx(30.0 + excess / 1e-3, abs=2.0)
    out.close()


def test_the_rise_names_the_hold_of_the_program_or_the_graphs_delay(no_watch):
    out, _ = _playing(FakeBackend(), latency=0.03)
    _play(out, 0.5)
    _hold(out, 0.1)
    out._lines.hold_watch.note(time.monotonic() - 0.01, 0.06)  # the ticker noted the hold late
    _look(out)
    assert out.rise is not None
    assert out.rise.gap >= 0.1
    assert out.rise.held == pytest.approx(0.06)
    assert out.longest_gap >= 0.1
    out.close()


def test_a_catch_up_beyond_the_ceiling_is_named(no_watch):
    out, _ = _playing(FakeBackend(), latency=0.03)
    _play(out, 0.5)
    _hold(out, 0.8)
    _look(out)
    assert out.rise is not None
    assert out.rise.over_ceiling
    out.close()


def test_the_flows_catch_up_of_its_own_start_is_skipped(monkeypatch):
    """The device took long to open: the flow writes what it owes at once, after playback started."""
    monkeypatch.setattr(importlib.import_module("haybale_audio.io.lines"), "WATCH_SECONDS", 3600.0)
    out, _ = _playing(FakeBackend(), latency=0.03)
    for _ in range(round(0.15 * RATE / BLOCK)):
        out.write(_block(0.5))
    assert out.skipped_frames > 0.1 * RATE, "not kept as latency"
    assert out.dropped_frames == 0, "nothing audible was lost: no dropout"
    out.close()


def test_a_dropouts_catch_up_is_kept_after_the_start(monkeypatch):
    monkeypatch.setattr(importlib.import_module("haybale_audio.io.lines"), "WATCH_SECONDS", 3600.0)
    out, _ = _playing(FakeBackend(), latency=0.03)
    time.sleep(0.1)  # a hold: the device plays on, the flow writes nothing
    for _ in range(round(0.1 * RATE / BLOCK)):
        out.write(_block(0.5))
    assert out.skipped_frames < 0.01 * RATE, "the hold's catch-up is kept"
    out.close()


def test_a_latency_change_while_it_plays_applies_at_once(no_watch):
    out, stream = _playing(FakeBackend(), latency=0.03)
    _play(out, 0.5)
    out.set_latency(0.1)
    assert not out.playing, "the ring starts again from empty: one dropout"
    assert out.target_frames == 4800 - 240, "less the device's own 5 ms"
    while not out.playing:
        out.write(_block(0.5))
    _look(out)
    assert out.depth >= out.target_frames
    out.set_latency(0.8)
    assert out.target_frames == 38400 - 240
    assert out.ceiling_frames > out.target_frames, "a ring that holds it"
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
    assert out.target_frames == 1440 - 240, "less the device's own 5 ms"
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
    out = _output(FakeBackend(), latency=0.04)
    out.write(_block(0.1))
    at = time.mktime((2026, 12, 8, 12, 3, 10, 0, 0, -1))
    _raised(out, LatencyRise(at, gap=0.082, held=0.080))
    assert mod.latency_text(out) == (
        "latency 140 ms (minimum 40): raised at 12:03:10 after the program was busy for 80 ms; "
        "back to 40 ms within 2 minutes if it doesn't happen again"
    )
    _raised(out, LatencyRise(at, gap=0.082))
    assert "after the graph delivered nothing for 82 ms" in mod.latency_text(out)
    out.close()


def test_status_names_the_ceiling_when_a_hold_was_longer(no_watch):
    mod = importlib.import_module("haybale_audio.nodes.device_out")
    out = _output(FakeBackend(), latency=0.04)
    out.write(_block(0.1))
    at = time.mktime((2026, 12, 8, 12, 3, 10, 0, 0, -1))
    _raised(out, LatencyRise(at, gap=0.8, held=0.8, over_ceiling=True))
    assert mod.latency_text(out).startswith(
        "latency 140 ms (minimum 40, at most 505): at 12:03:10 the program was busy for 800 ms, "
        "longer than the ring holds; back to 40 ms"
    )
    out.close()


def test_the_badge_hint_carries_the_numbers(no_watch):
    mod = importlib.import_module("haybale_audio.nodes.device_out")
    from haybale_audio.manager.dropouts import DEVICE_DRY, GRAPH_LATE

    out = _output(FakeBackend(), latency=0.04)
    out.write(_block(0.1))
    assert mod.dropout_hint(DEVICE_DRY, out) == DEVICE_DRY.hint, "no numbers before a rise"
    _raised(out, LatencyRise(0.0, gap=0.8, held=0.8, over_ceiling=True))
    assert mod.dropout_hint(DEVICE_DRY, out) == (
        f"{DEVICE_DRY.hint} Last, the program was busy for 800 ms (latency 140 ms, at most 505 ms)."
    )
    out.longest_gap = 0.35
    assert mod.dropout_hint(GRAPH_LATE, out) == f"{GRAPH_LATE.hint} Its longest delay: 350 ms."
    out.close()
