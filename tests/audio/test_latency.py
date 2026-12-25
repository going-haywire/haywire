"""Latency that follows the load: the rate controller, the hold ticker, Device Out's rise and its status."""

from __future__ import annotations

import importlib
import logging
import re
import sys
import threading
import time
from collections.abc import Callable

import pytest

from haybale_audio.dsp.resample import GLIDE_EASE, LatencyController
from haybale_audio.io.device import DeviceOutput, LatencyRise
from haybale_audio.io.hold_watch import HoldWatch
from tests.audio.test_device_out import FakeBackend, _block, _look, _output, _playing
from tests.wait import linux_only, wait_until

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


def _return(controller: LatencyController, excess: float) -> tuple[float, list[float]]:
    """Play from ``excess`` seconds above the band; return the seconds until the band, and each trim."""
    band = controller.target + round(controller.band * RATE)
    fill, seconds, trims = band + excess * RATE, 0.0, []
    while fill > band and seconds < 900:
        trims.append(controller.update(round(fill), BLOCK / RATE))
        fill -= BLOCK * trims[-1]
        seconds += BLOCK / RATE
    return seconds, trims


@pytest.mark.parametrize(
    ("speed", "excess"),
    [(0.001, 0.45), (0.005, 0.45), (0.02, 0.1)],
    ids=["at the drift's own 1 ms/s", "reaching its speed", "too short to reach it"],
)
def test_the_return_takes_the_time_the_status_says(speed, excess):
    """``seconds_to`` is what the status's "back within" is made of (#446)."""
    controller = LatencyController(1440, RATE, glide=speed, band=0.02)
    seconds, trims = _return(controller, excess)
    assert seconds == pytest.approx(controller.seconds_to(excess), rel=0.02)
    assert max(trims) <= max(speed, controller.max_trim) + 1e-12, "never faster than the return speed"


def test_the_return_eases_in_and_out_so_its_pitch_never_jumps():
    controller = LatencyController(1440, RATE, glide=0.02, band=0.02)
    _, trims = _return(controller, 0.45)
    assert max(trims) == pytest.approx(0.02), "it reaches 20 ms a second: 2 % faster"
    steps = [abs(b - a) for a, b in zip(trims, trims[1:], strict=False)]
    assert max(steps) <= 2 * GLIDE_EASE * BLOCK / RATE + 1e-12, "a few ppm a block, never a step"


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


def test_the_last_release_ends_the_hold_watchs_thread():
    """A ticker still running after its last user wakes 200 times a second in whatever runs next (#614)."""
    before = set(threading.enumerate())
    watch = HoldWatch()
    watch.acquire()
    started = [t for t in threading.enumerate() if t not in before and t.name == "audio-hold-watch"]
    assert started, "the first user starts the ticker"
    watch.release()
    assert not any(t.is_alive() for t in started)


@linux_only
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


class _Clock:
    """Device Out's clock (``clock=``), which only the test moves on: a hold is as long as the test
    says, however late a loaded runner wakes (CI on macOS slept 94 ms for 30). It starts years past
    the real monotonic clock, so the hold watch's own ticks never fall within its spans.
    """

    def __init__(self) -> None:
        self.now = 1e8

    def __call__(self) -> float:
        return self.now


def _hold(out: DeviceOutput, seconds: float, clock: _Clock) -> None:
    """The program holds the interpreter for ``seconds``: the device plays on, then the flow catches up."""
    stream = _stream_of(out)
    owed = round(seconds * RATE / BLOCK)
    for _ in range(owed):
        stream.period(BLOCK)
    clock.now += seconds  # the producer's delay, as the writer measures it
    for _ in range(owed):
        out.write(_block(0.5))


def _stream_of(out: DeviceOutput):
    line = out.line
    assert line is not None
    return line._stream


def _play(out: DeviceOutput, seconds: float, clock: _Clock | None = None) -> None:
    """Play ``seconds`` in step: a block written, a period played, a look every 0.1 s; Device Out's
    ``clock`` moves on by each block.
    """
    stream = _stream_of(out)
    for tick in range(round(seconds * RATE / BLOCK)):
        if clock is not None:
            clock.now += BLOCK / RATE
        out.write(_block(0.5))
        stream.period(BLOCK)
        if tick % 19 == 0:
            _look(out)


def test_a_hold_longer_than_the_ring_grows_the_buffer_with_one_dropout(no_watch):
    clock = _Clock()
    out, _ = _playing(FakeBackend(), latency=0.03, clock=clock)
    _play(out, 1.0, clock)
    least = out.target_frames
    assert not out.grown
    _hold(out, 0.1, clock)
    _look(out)
    assert out.late == 1, "one dropout"
    _play(out, 0.5, clock)
    assert out.grown, "the ring kept the catch-up"
    assert out.depth > 0.1 * RATE, "the hold, and the floor in front of it"
    assert out.rise is not None
    for _ in range(3):
        _hold(out, 0.1, clock)
        _play(out, 0.5, clock)
    assert out.late == 1, "holds as long play clean"
    assert out.grown, "held up while the holds come again"
    out.set_drain_delay(0.0)
    grown = out.depth
    _play(out, 10.0, clock)
    assert out.depth < grown - 0.005 * RATE, "once they stop, the buffer drains"
    assert out.depth > least, "towards its least"
    out.close()


def test_seconds_back_waits_for_the_drain_delay_and_then_drains_at_its_speed(no_watch):
    clock = _Clock()
    out, _ = _playing(FakeBackend(), latency=0.03, drain_speed=0.005, drain_delay=20.0, clock=clock)
    _play(out, 0.5, clock)
    _hold(out, 0.1, clock)
    _play(out, 0.5, clock)
    excess = (out.depth - out.target_frames) / RATE
    assert 19.0 < out.seconds_back < 20.0 + excess / 0.005 + 2.0, "the delay, then the drain at 5 ms/s"
    out.set_drain_speed(0.0)
    assert 19.0 < out.seconds_back <= 20.0, "at 0, cut once the delay is over"
    out.close()


def test_the_rise_names_the_hold_of_the_program_or_the_graphs_delay(no_watch):
    clock = _Clock()
    out, _ = _playing(FakeBackend(), latency=0.03, clock=clock)
    _play(out, 0.5, clock)
    _hold(out, 0.1, clock)
    out._lines.hold_watch.note(clock.now - 0.01, 0.06)  # the ticker noted the hold late
    _look(out)
    assert out.rise is not None
    assert out.rise.gap == pytest.approx(0.1)
    assert out.rise.held == pytest.approx(0.06)
    assert out.longest_gap == pytest.approx(0.1)
    out.close()


def test_a_hold_longer_than_the_growth_grows_the_buffer_by_it_and_skips_only_then(no_watch):
    """#446: the rate controller aimed at the whole hold, above what the ring held, and the full
    ring refused its frames in small skips for 30 s.
    """
    clock = _Clock()
    out, _ = _playing(FakeBackend(), latency=0.03, growth=0.2, clock=clock)
    _play(out, 0.5, clock)
    _hold(out, 0.4, clock)
    _look(out)
    assert out.rise is not None
    assert out.rise.over_growth, "named in the log"
    assert out.depth <= out.target_frames + 0.2 * RATE, "grown by the growth at most"
    _play(out, 0.5, clock)
    skipped = out.dropped_frames
    _play(out, 3.0, clock)
    assert out.dropped_frames == skipped, "no more skips while it holds the buffer up"
    assert out.grown
    out.close()


def test_a_growth_of_0_keeps_the_latency_at_the_minimum_and_each_hold_drops_out(no_watch):
    """#446: the catch-up used to refill the ring a margin above its least latency, about 26 ms more."""
    clock = _Clock()
    out, _ = _playing(FakeBackend(), latency=0.03, growth=0.0, clock=clock)
    _play(out, 0.5, clock)
    for holds in (1, 2):
        _hold(out, 0.1, clock)
        _look(out)
        _play(out, 0.5, clock)
        assert out.late == holds, "every hold is a dropout"
        assert not out.grown
        assert out.depth <= out.target_frames + 2 * BLOCK, "refilled to its least latency, no further"
    out.close()


def test_the_ceiling_follows_the_minimum_and_the_growth_down_as_well_as_up(no_watch):
    """#446: a ring made larger for a high Minimum latency kept its ceiling once it was lowered."""
    out, _ = _playing(FakeBackend(), latency=0.05, growth=0.5)
    ceiling = out.ceiling_frames
    assert ceiling == out.target_frames + 0.5 * RATE, "the least latency and the growth"
    out.set_latency(0.9)
    assert out.ceiling_frames == out.target_frames + 0.5 * RATE, "the growth on top of any minimum"
    out.set_latency(0.05)
    assert out.ceiling_frames == ceiling
    out.set_growth(0.2)
    assert out.ceiling_frames == out.target_frames + 0.2 * RATE
    out.close()


def test_a_growth_larger_than_the_ring_takes_a_larger_one(no_watch):
    out, stream = _playing(FakeBackend(), latency=0.05)
    out.set_growth(2.0)
    assert out.ceiling_frames == out.target_frames + 2.0 * RATE, "the ring holds it"
    while not out.playing:
        out.write(_block(0.5))
    assert stream.period(BLOCK).any(), "the new ring plays"
    out.close()


def test_a_growth_lowered_below_what_the_buffer_grew_cuts_it_at_once(no_watch):
    clock = _Clock()
    out, _ = _playing(FakeBackend(), latency=0.03, clock=clock)
    _play(out, 0.5, clock)
    _hold(out, 0.2, clock)
    _play(out, 0.5, clock)
    assert out.grown
    out.set_growth(0.05)
    assert not out.playing, "the ring starts again from empty: one dropout"
    _play(out, 0.5, clock)
    assert out.playing
    assert not out.grown
    out.close()


def test_at_drain_speed_0_the_grown_part_is_cut_once_the_drain_delay_is_over(no_watch):
    clock = _Clock()
    out, _ = _playing(FakeBackend(), latency=0.03, drain_speed=0.0, clock=clock)
    _play(out, 0.5, clock)
    _hold(out, 0.1, clock)
    _play(out, 2.0, clock)
    assert out.grown, "held up while the delay lasts"
    out.set_drain_delay(0.0)
    _look(out)
    assert not out.playing, "cut at once: the ring starts again from empty, one dropout"
    _play(out, 0.5, clock)
    assert out.playing
    assert not out.grown
    out.close()


def test_the_flows_catch_up_of_its_own_start_is_skipped(monkeypatch):
    """The device took long to open: the flow writes what it owes at once, after playback started."""
    monkeypatch.setattr(importlib.import_module("haybale_audio.io.lines"), "WATCH_SECONDS", 3600.0)
    out, _ = _playing(FakeBackend(), latency=0.03, clock=_Clock())  # the writes come at once after the start
    for _ in range(round(0.15 * RATE / BLOCK)):
        out.write(_block(0.5))
    assert out.skipped_frames > 0.1 * RATE, "not kept as latency"
    assert out.dropped_frames == 0, "nothing audible was lost: no dropout"
    out.close()


def test_a_dropouts_catch_up_is_kept_after_the_start(monkeypatch):
    monkeypatch.setattr(importlib.import_module("haybale_audio.io.lines"), "WATCH_SECONDS", 3600.0)
    clock = _Clock()
    out, _ = _playing(FakeBackend(), latency=0.03, clock=clock)
    clock.now += 0.1  # a hold: the device plays on, the flow writes nothing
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


# -- the status, the badge and the log ---------------------------------------------------------


def _grown(out: DeviceOutput, rise: LatencyRise) -> None:
    out.rise = rise
    out._fill = out.target_frames + 4800  # the buffer grew by 100 ms
    out._playing = True


def _numbers(text: str) -> set[int]:
    return {int(n) for n in re.findall(r"\d+", text)}


@pytest.mark.parametrize("speed", [0.005, 0.0], ids=["drains", "cut"])
def test_the_log_says_what_the_grown_buffer_waits_for_not_a_time(no_watch, speed):
    """Live check of #446: "cut at 10:49:19" never came; each later hold restarts the drain delay."""
    mod = importlib.import_module("haybale_audio.nodes.device_out")
    out = _output(FakeBackend(), latency=0.04, drain_speed=speed, drain_delay=10.0)
    out.write(_block(0.1))
    _grown(out, LatencyRise(time.mktime((2026, 12, 8, 12, 3, 10, 0, 0, -1)), gap=0.082, held=0.080))
    text = mod.grown_text(out)
    assert not re.search(r"\d\d:\d\d:\d\d", text), "no time it cannot keep"
    assert {10, round(out.shortest_hold * 1000)} <= _numbers(text), "the delay, and the shortest hold"
    assert {round(out.queue_ms), 140} <= _numbers(text), "what the buffer holds, the latency"
    out.close()


def test_a_short_hold_is_not_said_to_be_skipped(no_watch):
    """Live check of #446: after a 10 ms hold, "It did not grow: the graph skipped what it owed",
    though only a graph more than 0.5 s behind skips; the floor's silence hid the small growth.
    """
    mod = importlib.import_module("haybale_audio.nodes.device_out")
    out, _ = _playing(FakeBackend(), latency=0.03)
    _play(out, 0.5)
    short = LatencyRise(0.0, gap=0.010, held=0.010, buffer=0.006)
    assert out.queue_ms - out.floor_ms < short.gap * 1000 / 2, "beyond the floor, no growth of half the hold"
    assert mod.catch_up_came(out, short), "too short to have been skipped"
    out.close()


def _dropout(out: DeviceOutput, clock: _Clock, hold: float = 0.1, *, catch_up: bool = True) -> None:
    """A hold longer than the buffer: the ring runs dry once, then the flow catches up, or skips it."""
    if catch_up:
        _hold(out, hold, clock)
    else:  # a clock more than RESYNC_AFTER behind skips what it owes
        stream = _stream_of(out)
        for _ in range(round(hold * RATE / BLOCK)):
            stream.period(BLOCK)
        clock.now += hold
        out.write(_block(0.5))
    _look(out)


def _warnings(caplog, mod) -> list[str]:
    records = [r for r in caplog.records if r.name == mod.__name__]
    return [r.getMessage() for r in records if r.levelno == logging.WARNING]


def _log(mod, now: list[float]):
    return mod.PlaybackLog(lambda: "Device Out 'Speakers'", clock=lambda: now[0])


def test_a_dropout_is_logged_once_its_catch_up_came(no_watch, caplog):
    """#446: the counts said that it dropped out, not how the hold compared with the buffer; and a
    line written before the catch-up came said the buffer grew to what it held before (live check).
    """
    mod = importlib.import_module("haybale_audio.nodes.device_out")
    clock = _Clock()
    out, _ = _playing(FakeBackend(), latency=0.03, clock=clock)
    _play(out, 0.5, clock)
    now = [0.0]
    log = _log(mod, now)
    log.look(out)
    caplog.set_level(logging.WARNING, logger=mod.__name__)
    _dropout(out, clock)
    log.look(out)
    assert not _warnings(caplog, mod), "it waits for the catch-up"
    _play(out, 0.2, clock)
    now[0] += 1.0
    log.look(out)
    (line,) = _warnings(caplog, mod)
    delay = out.last_delay
    assert delay is not None
    assert line.startswith("Device Out 'Speakers'"), "naming the node"
    numbers = _numbers(line)
    assert {round(delay.gap * 1000), round(delay.buffer * 1000)} <= numbers, "the hold, the buffer before it"
    assert round(out.queue_ms) in numbers, "what it grew to, measured once the catch-up came"
    assert delay.buffer < delay.gap < out.queue_ms / 1000, "it ran dry, then kept the hold"
    out.close()


def test_dropouts_while_one_waits_are_summed_into_its_line(no_watch, caplog):
    mod = importlib.import_module("haybale_audio.nodes.device_out")
    clock = _Clock()
    out, _ = _playing(FakeBackend(), latency=0.03, growth=0.0, clock=clock)  # every hold drops out
    _play(out, 0.5, clock)
    now = [0.0]
    log = _log(mod, now)
    log.look(out)
    caplog.set_level(logging.WARNING, logger=mod.__name__)
    for _ in range(3):
        _dropout(out, clock)
        log.look(out)
        _play(out, 0.2, clock)
        now[0] += 0.4
    log.look(out)
    (line,) = _warnings(caplog, mod)
    assert 3 in _numbers(line), "all three in one line"
    out.close()


def test_a_dry_ring_that_played_no_silence_is_no_dropout_line(no_watch, caplog):
    """Live check round 2 of #446: lines said "0[ms] of silence"."""
    mod = importlib.import_module("haybale_audio.nodes.device_out")
    out, stream = _playing(FakeBackend(), latency=0.03)
    _play(out, 0.5)
    now = [0.0]
    log = _log(mod, now)
    log.look(out)
    caplog.set_level(logging.WARNING, logger=mod.__name__)
    _look(out)
    for _ in range(out.depth // BLOCK):  # the device plays the ring down to less than a period
        stream.period(BLOCK)
    short = BLOCK - out.depth % BLOCK - 6
    if short > 0:
        out.write(_block(0.5, frames=short))  # tops it up to a few frames less than a period
    stream.period(BLOCK)
    _look(out)
    assert out.late == 1, "found dry"
    assert 0 < out.silent_frames < RATE // 1000, "less than a millisecond of silence"
    log.look(out)
    now[0] += 1.0
    log.look(out)
    assert not _warnings(caplog, mod)
    out.close()


def test_a_line_names_only_a_hold_noted_since_the_last_and_bursts_are_summed(no_watch, caplog):
    """Live check round 2 of #446: lines named the same long-past hold again and again, one a second."""
    mod = importlib.import_module("haybale_audio.nodes.device_out")
    clock = _Clock()
    out, stream = _playing(FakeBackend(), latency=0.03, growth=0.0, clock=clock)
    _play(out, 0.5, clock)
    now = [0.0]
    log = _log(mod, now)
    log.look(out)
    caplog.set_level(logging.WARNING, logger=mod.__name__)
    _dropout(out, clock, 0.15)
    log.look(out)
    now[0] += 1.0
    log.look(out)
    (first,) = _warnings(caplog, mod)
    hold = out.last_delay
    assert hold is not None
    assert round(hold.gap * 1000) in _numbers(first)
    for _ in range(10):  # the flow writes on, slower than the device plays: dry again, with no new hold
        out.write(_block(0.5))
        for _ in range(3):
            stream.period(BLOCK)
    _look(out)
    assert out.late == 2
    now[0] += 1.0
    log.look(out)
    assert len(_warnings(caplog, mod)) == 1, "while dropouts go on, one line in 5 s"
    now[0] += 4.0
    log.look(out)
    second = _warnings(caplog, mod)[-1]
    assert out.last_delay is hold, "no new hold came"
    assert round(hold.gap * 1000) not in _numbers(second), "not named again"
    out.close()


def test_a_dropouts_line_names_the_hold_it_followed_not_a_delay_after_its_catch_up(no_watch, caplog):
    """#452, live check of #449: after the mixer waited 88 ms, "dropout, 12[ms] of silence: no
    delivery for 12[ms]; buffer held 122[ms]. The hold was shorter than the buffer". The line,
    written a second later, named the catch-up's jitter and what the grown buffer held before it.
    """
    mod = importlib.import_module("haybale_audio.nodes.device_out")
    clock = _Clock()
    out, _ = _playing(FakeBackend(), latency=0.03, clock=clock)
    _play(out, 0.5, clock)
    before = round(out.queue_ms)
    now = [0.0]
    log = _log(mod, now)
    log.look(out)
    caplog.set_level(logging.WARNING, logger=mod.__name__)
    _dropout(out, clock, 0.088)
    log.look(out)
    _play(out, 0.1, clock)
    _hold(out, 0.012, clock)  # the catch-up's jitter, before the line is written
    _play(out, 0.2, clock)
    now[0] += 1.0
    log.look(out)
    (line,) = _warnings(caplog, mod)
    numbers = _numbers(line)
    assert {88, before} <= numbers, "the hold it followed, and what the buffer held before it"
    assert 12 not in numbers, "not the delay after the catch-up"
    out.close()


def test_a_dropout_after_a_hold_the_clock_skipped_names_that_hold_and_no_growth(no_watch, caplog):
    """#452, live check of #449: "dropout, 1684[ms] of silence: no delivery for 11[ms]; buffer held
    0[ms]. It grew to 0[ms]" after the mixer waited 1741 ms. The watch looked before the flow wrote
    again, and the line named a delay after the dropout.
    """
    mod = importlib.import_module("haybale_audio.nodes.device_out")
    clock = _Clock()
    out, stream = _playing(FakeBackend(), latency=0.05, clock=clock)
    _play(out, 0.5, clock)
    before = round(out.queue_ms)
    now = [0.0]
    log = _log(mod, now)
    log.look(out)
    caplog.set_level(logging.WARNING, logger=mod.__name__)
    for _ in range(round(0.7 * RATE / BLOCK)):  # the program is held: the device plays on
        stream.period(BLOCK)
    clock.now += 0.7
    _look(out)  # the watch wakes first
    out.write(_block(0.5))  # a clock more than 0.5 s behind skips what it owes
    log.look(out)
    _play(out, 0.1, clock)
    _hold(out, 0.011, clock)  # the catch-up's jitter, before the line is written
    _play(out, 0.2, clock)
    now[0] += 1.0
    log.look(out)
    (line,) = _warnings(caplog, mod)
    numbers = _numbers(line)
    assert {700, before} <= numbers, "the hold it followed, and what the buffer held before it"
    assert 11 not in numbers, "not the delay after it"
    assert round(out.queue_ms) not in numbers, "no growth claimed: the clock skipped what it owed"
    out.close()


def test_a_catch_up_the_graph_skipped_does_not_creep_the_buffer_up(no_watch):
    """Live check of #446: the rate controller stretched the audio towards a hold whose catch-up
    never came, so the buffer grew by 1 ms a second for nothing.
    """
    clock = _Clock()
    out, _ = _playing(FakeBackend(), latency=0.03, clock=clock)
    _play(out, 0.5, clock)
    _dropout(out, clock, 0.2, catch_up=False)
    _play(out, 10.0, clock)
    assert out.depth <= out.target_frames + 2 * BLOCK, "held where it is, not stretched up by 10 ms"
    assert not out.grown
    out.close()


def test_the_summary_names_a_minimum_latency_that_would_have_played_them_clean(no_watch, caplog):
    from haybale_audio.manager.dropouts import DEVICE_DRY

    mod = importlib.import_module("haybale_audio.nodes.device_out")
    clock = _Clock()
    out, _ = _playing(FakeBackend(), latency=0.03, growth=0.0, clock=clock)
    _play(out, 0.5, clock)
    now = [0.0]
    log = _log(mod, now)
    log.look(out)
    _dropout(out, clock, 0.15)
    log.look(out, DEVICE_DRY)
    caplog.clear()
    log.look(out, None)  # the node shows no dropouts any more
    summary = _warnings(caplog, mod)[-1]
    found = re.search(r"Minimum latency (\d+)\[ms\]", summary)
    assert found is not None
    assert int(found.group(1)) > 150 + 5, "the hold and the device's own latency"
    assert re.search(r"Buffer growth \d+\[ms\]", summary), "the other cure, since it may not grow"
    out.close()


def test_the_summary_offers_no_growth_where_the_graph_skipped_its_catch_up(no_watch, caplog):
    """Live check of #446: after holds the clock skipped, a larger growth would not have helped."""
    from haybale_audio.manager.dropouts import DEVICE_DRY

    mod = importlib.import_module("haybale_audio.nodes.device_out")
    clock = _Clock()
    out, _ = _playing(FakeBackend(), latency=0.03, growth=0.1, clock=clock)
    _play(out, 0.5, clock)
    now = [0.0]
    log = _log(mod, now)
    log.look(out)
    _dropout(out, clock, 0.6, catch_up=False)  # a clock more than 0.5 s behind skips
    log.look(out, DEVICE_DRY)
    caplog.clear()
    log.look(out, None)
    summary = _warnings(caplog, mod)[-1]
    assert re.search(r"Minimum latency \d+\[ms\]", summary)
    assert "Buffer growth" not in summary
    out.close()


def test_a_stall_is_logged_as_the_graph_stopping(no_watch, caplog):
    mod = importlib.import_module("haybale_audio.nodes.device_out")
    clock = _Clock()
    out, stream = _playing(FakeBackend(), latency=0.03, clock=clock)
    _play(out, 0.5, clock)
    now = [0.0]
    log = _log(mod, now)
    log.look(out)
    for _ in range(20):  # the graph stops: the device empties the ring, then nothing comes
        stream.period(BLOCK)
    clock.now += 0.25  # nothing came for 250 ms
    for _ in range(3):  # the first sees the last writes; two more find nothing written
        _look(out)
    assert out.stalls == 1
    _play(out, 0.5, clock)
    caplog.set_level(logging.WARNING, logger=mod.__name__)
    log.look(out)
    now[0] += 1.0
    log.look(out)
    (line,) = _warnings(caplog, mod)
    delay = out.last_delay
    assert delay is not None
    assert round(delay.gap * 1000) in _numbers(line), "how long the graph delivered nothing"
    out.close()


def test_the_debug_line_says_how_much_the_buffer_has_to_spare_over_the_holds(no_watch):
    mod = importlib.import_module("haybale_audio.nodes.device_out")
    clock = _Clock()
    out, _ = _playing(FakeBackend(), latency=0.03, clock=clock)
    _play(out, 0.5, clock)
    _dropout(out, clock)
    _play(out, 0.5, clock)
    hold, buffer = out.longest_recent_delay * 1000, out.queue_ms
    assert buffer > hold, "the buffer grew past the hold"
    assert {round(hold), round(buffer - hold)} <= _numbers(mod.numbers_text(out)), "the hold, the spare"
    out.close()


def test_the_log_tells_each_growth_once_and_when_the_buffer_is_back(no_watch, caplog):
    """The numbers go to the log, not the node's status (#446): one line a change, not a stream."""
    mod = importlib.import_module("haybale_audio.nodes.device_out")
    clock = _Clock()
    out, _ = _playing(FakeBackend(), latency=0.03, drain_speed=0.02, drain_delay=0.0, clock=clock)
    _play(out, 0.5, clock)
    now = [0.0]
    log = _log(mod, now)
    caplog.set_level(logging.INFO, logger=mod.__name__)
    log.look(out)
    _dropout(out, clock)
    _play(out, 0.2, clock)
    for _ in range(4):  # it waits for the catch-up, the dropout's line, the growth, then nothing new
        now[0] += 1.0
        log.look(out)
    assert out.grown
    _play(out, 30.0, clock)  # drains at 20 ms a second, then lands within a period of its least
    assert not out.grown
    now[0] += 1.0
    log.look(out)
    infos = _infos(caplog, mod)
    assert len(infos) == 3, "playing, grown once, back"
    assert all(line.startswith("Device Out 'Speakers'") for line in infos), "naming the node"
    out.close()


def _infos(caplog, mod) -> list[str]:
    records = [r for r in caplog.records if r.name == mod.__name__]
    return [r.getMessage() for r in records if r.levelno == logging.INFO]


def _hovering(mod, caplog) -> tuple[DeviceOutput, Callable[[int], None]]:
    """A Device Out at its least latency, its log at INFO having said that it plays.

    Returns the output and a function that moves the fill by ``blocks``
    (written without a delay, or played without a write) and lets the log look.
    """
    out, stream = _playing(FakeBackend(), latency=0.03)
    _play(out, 0.5)
    now = [0.0]
    log = _log(mod, now)
    caplog.set_level(logging.INFO, logger=mod.__name__)
    log.look(out)

    def move(blocks: int) -> None:
        for _ in range(abs(blocks)):
            if blocks > 0:
                out.write(_block(0.5))
            else:
                stream.period(BLOCK)
        _look(out)
        now[0] += 0.5
        log.look(out)

    return out, move


def test_a_fill_hovering_at_the_grown_line_logs_its_growth_once(no_watch, caplog):
    """#492: a buffer held at the line where it counts as grown logged "drains" and "back at its
    least latency" at each crossing, every second or two.
    """
    mod = importlib.import_module("haybale_audio.nodes.device_out")
    out, move = _hovering(mod, caplog)
    move(3)  # 16 ms more: past the margin of 10 ms and a period of 5.3 ms
    assert out.grown
    crossings = 0
    for _ in range(4):  # a block either side of the line
        move(-1)
        crossings += not out.grown
        move(1)
        crossings += out.grown
    assert crossings == 8, "the fill crossed the line each time"
    assert len(_infos(caplog, mod)) == 2, "playing, grown once"
    out.close()


def test_a_grown_buffer_is_back_once_its_fill_is_within_a_period_of_its_least(no_watch, caplog):
    """The log leaves the grown state 10 ms below the line where it enters it (``BACK_MARGIN_S``)."""
    mod = importlib.import_module("haybale_audio.nodes.device_out")
    out, move = _hovering(mod, caplog)
    move(3)
    move(-2)  # a block more than at the start, which held just over the least: over a period
    assert out.queue_ms - out.target_ms > 1000 * out.period_frames / RATE, "above the line to leave"
    assert len(_infos(caplog, mod)) == 2, "playing, grown; not back yet"
    move(-1)
    assert out.queue_ms - out.target_ms <= 1000 * out.period_frames / RATE, "within a period"
    assert len(_infos(caplog, mod)) == 3, "back, once"
    out.close()


def test_a_hold_shorter_than_the_buffer_is_not_given_as_the_dropouts_cause(no_watch):
    """Live check round 3 of #446: "busy for 7[ms]; buffer held 63[ms]. It grew to 68[ms]"."""
    mod = importlib.import_module("haybale_audio.nodes.device_out")
    out = _output(FakeBackend(), latency=0.04)
    out.write(_block(0.1))
    _grown(out, LatencyRise(0.0, gap=0.007, held=0.007, buffer=0.063))
    text = mod.dropout_text(out, 1, 0, 144, out.rise)
    assert {7, 63} <= _numbers(text), "the hold, and the buffer that covered it"
    assert round(out.queue_ms) not in _numbers(text), "no growth claimed for it"
    out.close()


def test_the_summary_offers_no_setting_where_every_hold_was_shorter_than_the_buffer(no_watch, caplog):
    """Live check round 3 of #446: "Would have played clean: Minimum latency 63[ms]" with 63 to 130 held."""
    from haybale_audio.manager.dropouts import DEVICE_DRY

    mod = importlib.import_module("haybale_audio.nodes.device_out")
    clock = _Clock()
    out, stream = _playing(FakeBackend(), latency=0.05, clock=clock)
    _play(out, 0.5, clock)
    now = [0.0]
    log = _log(mod, now)
    log.look(out)
    clock.now += 0.03  # a hold of 30 ms, shorter than the 45 ms the buffer holds
    out.write(_block(0.5))
    for _ in range(10):  # then the flow writes on, slower than the device plays: dry
        out.write(_block(0.5))
        for _ in range(3):
            stream.period(BLOCK)
    _look(out)
    hold = out.last_delay
    assert hold is not None
    assert 0 < hold.gap < hold.buffer, "a hold noted, shorter than the buffer"
    log.look(out, DEVICE_DRY)
    now[0] += 1.0
    log.look(out, DEVICE_DRY)
    caplog.set_level(logging.WARNING, logger=mod.__name__)
    caplog.clear()
    log.look(out, None)
    (summary,) = _warnings(caplog, mod)
    assert "Minimum latency" not in summary, "no setting offered"
    assert "Buffer growth" not in summary
    out.close()


def test_the_badge_hint_says_what_to_change_without_numbers(no_watch):
    """The hint changes only with the cause; the numbers are the log's (#446)."""
    mod = importlib.import_module("haybale_audio.nodes.device_out")
    from haybale_audio.manager.dropouts import DEVICE_DRY, GRAPH_LATE

    out = _output(FakeBackend(), latency=0.04, growth=0.3)
    out.write(_block(0.1))
    _grown(out, LatencyRise(0.0, gap=0.8, held=0.8, over_growth=True))
    assert mod.dropout_hint(DEVICE_DRY, out) == DEVICE_DRY.hint
    assert mod.dropout_hint(GRAPH_LATE, out) == GRAPH_LATE.hint
    out.close()


def test_a_hold_longer_than_the_growth_is_logged_with_the_growth(no_watch):
    mod = importlib.import_module("haybale_audio.nodes.device_out")
    out = _output(FakeBackend(), latency=0.04, growth=0.3)
    out.write(_block(0.1))
    out.last_delay = LatencyRise(0.0, gap=0.8, held=0.8, over_growth=True, buffer=0.05)
    text = mod.dropout_text(out, 1, 0, 0, out.last_delay)
    assert {800, 50, 300} <= _numbers(text), "the hold, the buffer, the growth"
    out.close()


def test_the_badge_hint_of_a_buffer_that_may_not_grow_names_the_growth(no_watch):
    """Raising the Minimum latency is not the only cure once the Buffer growth is 0 (#446)."""
    mod = importlib.import_module("haybale_audio.nodes.device_out")
    from haybale_audio.manager.dropouts import DEVICE_DRY

    out = _output(FakeBackend(), latency=0.04, growth=0.0)
    out.write(_block(0.1))
    assert out.fixed
    assert mod.dropout_hint(DEVICE_DRY, out) != DEVICE_DRY.hint
    out.close()
