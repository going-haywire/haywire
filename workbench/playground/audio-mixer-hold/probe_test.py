"""#452: what an Audio Mixer's input queue does after a hold, measured in simulated time.

The graph: a source (Device In, or a File Player) -> Audio Mixer, ticked by an Audio Clock -> Device
Out. The real pieces: the Audio Mixer node in a graph, its ``PullBuffer`` inputs, ``DeviceOutput``
on the tests' fake device, ``DeviceInput`` on the tests' fake input, ``PlaybackLog``, and the Audio
Clock's own ``BlockPump``, run in the test thread: its sleeps move the simulated time on, during
which the fake device plays periods, the fake input records and the source delivers. A hold
freezes everything but the two devices, as when the program holds the interpreter. The File
Player's pump is modelled by its rule: after a hold over ``RESYNC_AFTER`` it skips its backlog.

After a hold, the clock's catch-up ticks and the source's catch-up blocks race on their own
threads in the studio. Both orders are measured: ``sources first`` and ``clock first``.

Run from the repository root::

    PYTHONPATH=. uv run pytest workbench/playground/audio-mixer-hold/probe_test.py \\
        -p tests.conftest -p tests.audio.conftest -s -q

Each case prints the mixer input's queue, Device Out's ring, its dropouts and the end-to-end
latency (from a ramp the source plays: each frame's value is its index), then the log lines.
"""

from __future__ import annotations

import importlib
import logging
import math
import threading
from types import SimpleNamespace

import numpy as np
import pytest

from haybale_audio.emitter import RESYNC_AFTER, BlockPump
from haybale_audio.io.device import DeviceInput
from haybale_audio.value import AudioBlock
from tests.audio.test_audio_mixer import _mixer, _sources
from tests.audio.test_device_in import FakeInputBackend
from tests.audio.test_device_out import FakeBackend, _look, _output

RATE, BLOCK = 48000, 256
STEP = BLOCK / RATE
SCALE = 1e7
"""A source frame's value is its index / SCALE, so a frame played says when it was recorded."""
START = 1e8
"""Simulated seconds at the start: far from the real monotonic clock the hold watch ticks by."""


class World:
    """The graph and its two devices in simulated time; ``run`` drives it by the clock's pump."""

    def __init__(self, graph, source: str, order: str) -> None:
        self.now = START
        self.played_until = self.now
        self.looked_at = self.now
        self.source, self.order = source, order
        self.out = _output(FakeBackend(), latency=0.05, growth=0.5, clock=lambda: self.now)
        mixer = _mixer(graph)
        (self.event,) = _sources(graph, mixer, 1)
        self.mixer = mixer.node
        self.made = 0  # source frames made so far
        self.owed: list[AudioBlock | None] = []  # source blocks made, not yet delivered
        self.held = False
        self.mixer_silent = 0  # frames of silence the mixer mixed once it played
        if source == "device_in":
            backend = FakeInputBackend(channels=1)
            self.device = DeviceInput(None, backend=backend)
            self.device.open()
            assert backend.stream is not None
            self.in_stream = backend.stream
        self.samples: list[tuple[float, float, int, float, int, float]] = []
        mod = importlib.import_module("haybale_audio.nodes.device_out")
        self.log = mod.PlaybackLog(lambda: "Device Out 'Sim'", clock=lambda: self.now)
        self.logged_at = self.now

    def _make_source_block(self) -> None:
        index = np.arange(self.made, self.made + BLOCK, dtype=np.float64)
        self.made += BLOCK
        data = (index / SCALE).astype(np.float32)
        if self.source == "device_in":
            self.in_stream.callback(data[:, None], False, 0)  # the device records, held or not
            self.owed.append(None)  # a block for the pump to read
        else:
            self.owed.append(AudioBlock(data[None, :], RATE))

    def deliver_sources(self) -> None:
        """The source's pump delivers what it owes, each block through its Audio Event."""
        while self.owed:
            item = self.owed.pop(0)
            block = self.device.read() if self.source == "device_in" else item
            assert block is not None
            self.event.out("audio", block)

    def advance(self, seconds: float) -> None:
        """Move the time on: the device plays, the input records, and unless held the source delivers."""
        self.now += seconds
        while self.played_until + STEP <= self.now + 1e-12:
            self.played_until += STEP
            line = self.out.line
            played = line._stream.period(BLOCK) if line is not None else None
            if not self.held or self.source == "device_in":
                self._make_source_block()  # a file player reads only while not held
            latency = math.nan
            if played is not None and played[:, 0].any():
                latency = (self.made - played[-1, 0] * SCALE) * 1000 / RATE
            if not self.held:
                self.deliver_sources()
                if self.played_until - self.looked_at >= 0.1:  # the Line's watch
                    self.looked_at = self.played_until
                    _look(self.out)
            buffer = self.mixer.hb_buffers.get(0)
            self.samples.append(
                (
                    self.played_until - START,
                    buffer.depth * 1000 / RATE if buffer is not None else math.nan,
                    buffer.restarts if buffer is not None else 0,
                    self.out.queue_ms,
                    self.out.late,
                    latency,
                )
            )

    def hold(self, seconds: float) -> None:
        """The program holds the interpreter: only the devices go on. Then the source catches up."""
        self.held = True
        self.advance(seconds)
        self.held = False
        if self.source == "file":  # its pump: a backlog over RESYNC_AFTER is skipped, one block goes out
            if seconds > RESYNC_AFTER:
                self._make_source_block()
            else:
                for _ in range(round(seconds / STEP)):
                    self._make_source_block()
        if self.order == "sources first":
            self.deliver_sources()
        # clock first: the pump's catch-up ticks run back to back; the source delivers at its next sleep

    def run(self, seconds: float, holds: list[tuple[float, float]], jitter: float = 0.0) -> None:
        """Play ``seconds`` with ``holds`` (when, how long); a ``jitter`` delay 150 ms after the first."""
        tick = AudioBlock.silence(1, BLOCK, RATE)
        end = self.now + seconds
        pending = sorted(holds)
        first_end = pending[0][0] + pending[0][1]
        state = {"jittered": False, "playing": False}

        def produce() -> AudioBlock | None:
            if self.now >= end:
                return None
            if pending and self.now - START >= pending[0][0]:
                self.hold(pending.pop(0)[1])
            if jitter and not state["jittered"] and self.now - START >= first_end + 0.15:
                state["jittered"] = True
                self.hold(jitter)  # a short delay after the catch-up, before the dropout's line
            return tick

        def deliver(block: AudioBlock, number: int, at: float) -> None:
            self.mixer.hb_tick(block)
            mixed = self.mixer.ports["mixed"].get_value()
            if mixed.data.any():
                state["playing"] = True
            elif state["playing"]:
                self.mixer_silent += mixed.frames
            self.out.write(mixed)
            if self.now - self.logged_at >= 0.5:  # Device Out's report, every STATUS_INTERVAL
                self.logged_at = self.now
                self.log.look(self.out)

        class Sleep(threading.Event):
            def wait(inner, timeout: float | None = None) -> bool:  # noqa: N805
                self.advance(timeout or 0.0)
                return False

        pump = BlockPump(produce, deliver)
        pump._stop = Sleep()
        pump._run()


@pytest.fixture
def world(monkeypatch, graph_with_library_system):
    """A ``World`` factory; the clock's pump and the mixer read the simulated time."""
    monkeypatch.setattr(importlib.import_module("haybale_audio.io.lines"), "WATCH_SECONDS", 3600.0)
    made: list[World] = []
    clock = SimpleNamespace(monotonic=lambda: made[-1].now)
    monkeypatch.setattr(importlib.import_module("haybale_audio.emitter"), "time", clock)
    monkeypatch.setattr(importlib.import_module("haybale_audio.nodes.audio_mixer"), "time", clock)

    def make(source: str, order: str) -> World:
        made.append(World(graph_with_library_system, source, order))
        return made[-1]

    return make


def _report(world: World, label: str, until: float, caplog) -> None:
    times, depth, restarts, ring, late, latency = np.array(world.samples).T
    print(f"\n=== {label}")
    for at in (1.0, 2.0, 2.5, 3.0, 3.5, 5.0, 10.0, 20.0, 40.0, 60.0, 120.0):
        i = int(np.searchsorted(times, at))
        if at > until or i >= len(times):
            break
        print(
            f"t={times[i]:6.1f}s  mixer input {depth[i]:6.1f}[ms] (restarts {int(restarts[i])})  "
            f"Device Out ring {ring[i]:5.1f}[ms] (dropouts {int(late[i])})  end to end {latency[i]:6.1f}[ms]"
        )
    buffer = world.mixer.hb_buffers[0]
    print(
        f"mixer: mixed {world.mixer_silent * 1000 / RATE:.1f}[ms] of silence once it played; "
        f"its queue dropped {buffer.overruns * 1000 / RATE:.1f}[ms] when full"
    )
    for record in caplog.records:
        if record.levelno >= logging.WARNING and record.name.endswith(("device_out", "audio_mixer")):
            print("LOG", record.getMessage())


@pytest.mark.integration
@pytest.mark.parametrize("source", ["device_in", "file"])
@pytest.mark.parametrize("order", ["sources first", "clock first"])
def test_a_hold_of_1_s(world, source, order, caplog):
    """#452 step 1: how far the mixer's input queue grows after a hold of 1 s, and how long it stays."""
    caplog.set_level(logging.WARNING)
    w = world(source, order)
    w.run(125.0, [(2.0, 1.0)])
    _report(w, f"{source}, {order}: a hold of 1 s at 2 s", 125.0, caplog)


@pytest.mark.integration
@pytest.mark.parametrize("hold", [0.058, 0.088, 0.213])
@pytest.mark.parametrize("order", ["sources first", "clock first"])
def test_a_short_hold_then_a_jitter_delay(world, order, hold, caplog):
    """#452 finding 1: the waits of the live check, each followed by a delay of 12 ms."""
    caplog.set_level(logging.WARNING)
    w = world("file", order)
    w.run(6.0, [(2.0, hold)], jitter=0.012)
    _report(w, f"file, {order}: a hold of {hold * 1000:.0f} ms at 2 s, a delay of 12 ms after", 6.0, caplog)


@pytest.mark.integration
@pytest.mark.parametrize("order", ["sources first", "clock first"])
def test_a_second_hold_as_long(world, order, caplog):
    """#452: Device Out's grown ring plays the second hold clean; does the mixer's input?"""
    caplog.set_level(logging.WARNING)
    w = world("file", order)
    w.run(6.0, [(2.0, 0.088), (4.0, 0.088)])
    _report(w, f"file, {order}: holds of 88 ms at 2 s and at 4 s", 6.0, caplog)


@pytest.mark.integration
def test_the_grown_input_drains_after_the_drain_delay(world, caplog):
    """#452, decision 2 a: the input grown by a wait holds it for the Drain delay, then drains."""
    caplog.set_level(logging.INFO, logger="haybale_audio.nodes.audio_mixer")
    w = world("file", "clock first")
    w.run(60.0, [(2.0, 0.088)])
    times, depth, *_ = np.array(w.samples).T
    print("\n=== file, clock first: a hold of 88 ms at 2 s, then 58 s with no hold")
    for at in (3.0, 20.0, 31.0, 32.0, 35.0, 40.0, 45.0, 50.0, 55.0, 59.0):
        print(f"t={at:5.1f}s  mixer input {depth[int(np.searchsorted(times, at))]:6.1f}[ms]")
    for record in caplog.records:
        if record.name.endswith("audio_mixer") and record.levelno >= logging.INFO:
            print("LOG", record.getMessage())
