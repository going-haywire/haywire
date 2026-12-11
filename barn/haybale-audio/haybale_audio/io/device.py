"""Playing AudioBlocks on a sound device, and taking them from one, through the device's Line.

The devices are reached through this computer's sound system (``sound_system``): JACK on Linux,
PortAudio on macOS and Windows. Every stream is a Line (``haybale_audio.io.lines``), shared by
everything that uses the device; ``DeviceOutput`` and ``DeviceInput`` are one user's side of it.
"""

from __future__ import annotations

import logging
import math
import queue
import sys
import threading
import time
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from haybale_audio.dsp.buffer import FADE_SECONDS, fade_in_gains
from haybale_audio.dsp.channels import fit
from haybale_audio.dsp.reblock import Reblocker
from haybale_audio.dsp.resample import LatencyController, StreamResampler
from haybale_audio.io import lines as io_lines
from haybale_audio.io.devices import Kind, find, label
from haybale_audio.io.lines import (
    LINE_BLOCK,
    DeviceAbsent,
    InputLine,
    LineClosed,
    Lines,
    OutputLine,
)
from haybale_audio.io.rt_streams import RING_SECONDS
from haybale_audio.io.sound_system import sound_system
from haybale_audio.io.streams import InputBackend, OutputBackend, OutputRing
from haybale_audio.value import AudioBlock
from haywire.api import Refusal

logger = logging.getLogger(__name__)

#: Seconds of the flow's jitter a raised ring holds beyond the producer's delay and a device period
#: (spikes S2b, S7), and the fallback's ring beyond a period (``OutputLine.holds_buffer``).
JITTER_SECONDS = 0.020
#: Seconds between a waiting user's tries to take its Line when nothing changed meanwhile.
RETRY_SECONDS = 2.0
#: Seconds an output ring holds at least, so a change of the buffer growth seldom takes a new ring.
OUTPUT_RING_SECONDS = 2.0
#: Seconds a Device Out's buffer may grow above its least latency, given none, and Audio settings'
#: default. The one-buffer design's evidence: 500 ms keeps the catch-up after holds of 150 ms.
DEFAULT_GROWTH_SECONDS = 0.5
#: The drain speed of a Device Out given none, and Audio settings' default: seconds of grown
#: buffer drained a second (5 ms a second, 0.5 % faster, 9 cents higher meanwhile).
DEFAULT_DRAIN_SPEED = 0.005
#: Blocks of room an output ring has beyond its least latency where that comes near its size.
RING_HEADROOM_BLOCKS = 4
#: Seconds the ring's fill may stand above its least latency, besides a device period, before the
#: buffer counts as grown: within it the rate controller only absorbs clock drift.
RAISED_MARGIN_SECONDS = 0.010
#: Seconds a long delay of the producer holds the grown buffer up, given none, and Audio settings'
#: default (the drain delay): the ring holds the delay and the floor until no delay as long came
#: for this long, then drains. Model loads hold the program in bursts: a ring raised to exactly
#: one hold ran dry at the next.
DEFAULT_DRAIN_DELAY_SECONDS = 30.0
#: Looks of the Line's watch that find a playing ring empty, with nothing written, before it stalls.
STALL_LOOKS = 2
#: Seconds a look of the Line's watch may come later than its interval and still steer the rate
#: controller. A later look ran just after the program held the interpreter, when the device had
#: played on and the flow had not written its catch-up yet: its fill reads low, and steering on it
#: would raise the fill until the ring overflows.
LATE_LOOK_SECONDS = 0.02
#: Seconds after playback starts in which the ring's fill is held at its least latency: the flow's
#: catch-up of its own start (the device took long to open) is skipped, not kept as latency. A
#: dropout's catch-up still is: the ring ran dry first.
START_SECONDS = 1.0
#: Fewest seconds between two tries, however often the devices change: a device that opens and
#: fails again at once is not opened in a loop.
MIN_RETRY_SECONDS = 0.25

#: The Device setting's entry for the device the sound system chooses.
DEFAULT_DEVICE = "System default"

#: Returns the device a user opens now: a name, an index, or ``None`` for the default.
#: Raises ``DeviceAbsent`` while the device is not there, ``Refusal`` for one that cannot be.
Resolve = Callable[[], str | int | None]


def device_options(kind: Kind, current: str | None = None) -> dict[str, str]:
    """Return the Device menu: each entry's name, the value saved, with what it delivers as its label.

    The first entry is ``DEFAULT_DEVICE``. Only the entries that work on this system are listed;
    ``current``, a saved name no longer listed, stays in the menu marked as such. Only
    ``DEFAULT_DEVICE`` (and ``current``) without a sound system.
    """
    entries, default = sound_system().entries(kind)
    options = {DEFAULT_DEVICE: _default_label(default, kind)}
    for entry in entries:
        if entry.offered and entry.name not in options:
            options[entry.name] = label(entry, kind, sys.platform)
    if current and current not in options:
        options[current] = f"{current} (not listed: may not work)"
    return options


def refreshed_device_options(kind: Kind, current: str | None = None) -> dict[str, str]:
    """Read the sound devices again (see ``refresh_devices``), then return ``device_options``."""
    refresh_devices()
    return device_options(kind, current)


def _default_label(default: Any, kind: Kind) -> str:
    if default is None:
        return DEFAULT_DEVICE
    return label(default, kind, sys.platform).replace(default.name, DEFAULT_DEVICE, 1)


def refresh_devices() -> bool:
    """Read the sound devices again; return whether the menus now list them as they are.

    Through JACK the list is always current. PortAudio reads its list once, when it starts, so a
    device plugged in later is missing until it restarts, which it can only while no stream is open.
    """
    return sound_system().refresh()


def own_lines(
    output_backend: OutputBackend | None = None,
    input_backend: InputBackend | None = None,
) -> Lines:
    """Lines of one user alone, with no grace period: a device used outside an app (a test, a script)."""
    return Lines(
        lambda: output_backend or sound_system().output_backend(),
        lambda: input_backend or sound_system().input_backend(),
    )


class _Retry:
    """When a waiting user tries its Line again: on a new ``Lines.generation``, or each ``RETRY_SECONDS``.

    Never twice within ``MIN_RETRY_SECONDS``; the first try is due at once.
    """

    def __init__(self) -> None:
        self._at = 0.0
        self._generation: int | None = None

    def reset(self) -> None:
        self._generation = None

    @property
    def first(self) -> bool:
        return self._generation is None

    def due(self, lines: Lines) -> bool:
        if self._generation is None:
            return True
        waited = time.monotonic() - self._at
        if lines.generation != self._generation:
            return waited >= MIN_RETRY_SECONDS
        return waited >= RETRY_SECONDS

    def tried(self, lines: Lines) -> None:
        self._at = time.monotonic()
        self._generation = lines.generation


@dataclass
class LatencyRise:
    """The dropout after which a Device Out's latency rose, and what caused it.

    Attributes:
        at: When the ring ran dry (``time.time()``).
        gap: Seconds the producer wrote nothing, around then: its longest delay.
        held: Seconds the program held the interpreter around then (``HoldWatch``); 0 when it did not.
        over_growth: Whether the catch-up would have grown the buffer beyond its growth, so some
            of it was skipped.
        buffer: Seconds the buffer held just before the delay: what played while nothing came.
    """

    at: float
    gap: float = 0.0
    held: float = 0.0
    over_growth: bool = False
    buffer: float = 0.0


class DeviceOutput:
    """Plays the blocks passed to ``write`` on an output device, through the device's Line.

    The first block takes the Line, which plays at the device's rate on all of its channels; the
    block is fitted to the device's channels (a mono block plays on both speakers of a stereo
    device, a stereo one on the first two of eight). Each block is converted to the device's rate
    and written straight into this user's ring on the Line (``OutputLine.ring``), whose callback
    plays it: the ring is the only buffer between the flow and the device, and every user of the
    Line has its own. Each start fades in.

    **The latency follows the load.** ``latency`` is the least latency heard, the device's own
    included (``OutputLine.device_latency``). Playback starts once the ring holds its least latency
    (``target_frames``): ``latency`` less the device's own, and at least a device period (or a
    block, where that is longer). Where the device's latency and a period take more than
    ``latency``, the least latency is above it (``lifted``). After the program held the
    interpreter longer than the ring's fill, the ring runs dry (one dropout), the flow writes what
    it owes at once and the ring keeps it: the latency rose by itself to the hold (``rise`` says
    when, and why), and further holds as long play clean.

    **How far and how fast.** The latency is what is heard: what the buffer (the ring) holds and
    the device's own latency. ``growth`` is how far the buffer may grow above its least latency
    after a hold (``ceiling_frames``): the part of a catch-up beyond it is not queued
    (``rise.over_growth``), and counted in ``dropped_frames``. A growth of 0 keeps the latency at
    the least (``fixed``): a catch-up refills the ring to it alone, and every hold is a dropout.
    Once no delay as long came for ``drain_delay`` seconds, the grown buffer drains at
    ``drain_speed`` seconds a second, by playing that much faster (``LatencyController``); at 0 it
    is cut at once instead, which is one dropout. The same rate controller absorbs the drift
    between the producer's clock and the device's; a look that came late, after a hold, does not
    steer it (``LATE_LOOK_SECONDS``). ``set_latency``, ``set_growth``, ``set_drain_speed`` and
    ``set_drain_delay`` apply while it plays: a new least latency, or a growth below what the
    buffer grew now, starts the ring again (one dropout). Where the stream holds the Minimum
    latency itself (``OutputLine.holds_buffer``, PortAudio's blocking fallback), ``latency`` is the
    stream's, and the ring holds only a period and ``JITTER_SECONDS``.

    The Line's watch reads the ring's counts (``look``): ``late`` counts the looks that found it
    had run dry while it played, which played silence (``dropped_frames`` counts those frames too).
    A ring found empty, with nothing written, in ``STALL_LOOKS`` looks in a row has stalled (the
    flow stopped delivering): it leaves the sum, counted in ``stalls``, and starts again once it
    holds its least latency.

    While the device is not there (not plugged in, or its Line closed when it went away), the
    blocks are dropped and counted in ``dropped``, ``waiting`` says why, and the next ``write`` after
    a change of the devices (or every ``RETRY_SECONDS``) takes the Line again.

    Args:
        device: The device to open when ``resolve`` is not given: a name, an index, ``None`` the
            default.
        latency: The least latency heard in seconds, the device's own included: the ring holds the
            rest when nothing raised it. ``None`` as little as the device allows.
        backend: The backend of a Line of this user alone (``own_lines``), when ``lines`` is not given.
        lines: The Lines to take the device's from: the app's, shared with every other user.
        resolve: Returns the device to open now (``Resolve``).
        growth: Seconds the buffer may grow above its least latency after a hold; 0 never.
        drain_speed: Seconds of grown buffer drained a second; 0 cuts it at once.
        drain_delay: Seconds without a hold as long before the grown buffer drains.
        clock: Returns the monotonic seconds the producer's delays, the looks and the drain are
            timed by, the ``HoldWatch``'s too; a test moves its own on instead of sleeping.
    """

    def __init__(
        self,
        device: str | int | None = None,
        latency: float | None = None,
        backend: OutputBackend | None = None,
        *,
        lines: Lines | None = None,
        resolve: Resolve | None = None,
        growth: float = DEFAULT_GROWTH_SECONDS,
        drain_speed: float = DEFAULT_DRAIN_SPEED,
        drain_delay: float = DEFAULT_DRAIN_DELAY_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if latency is not None and latency < 0:
            raise ValueError(f"latency must not be negative, got {latency}")
        if min(growth, drain_speed, drain_delay) < 0:
            raise ValueError(
                f"growth, drain_speed and drain_delay must not be negative, got {growth}, "
                f"{drain_speed} and {drain_delay}"
            )
        self._device = device
        self._resolve: Resolve = resolve or (lambda: device)
        self._latency = latency
        self._growth = growth
        self._drain_speed = drain_speed
        self._drain_delay = drain_delay
        self._clock = clock
        self._refill = 0
        """Frames of a catch-up still to come while the latency is ``fixed``: it refills to the least."""
        self._lines = lines or own_lines(output_backend=backend)
        self._lock = threading.Lock()
        """Held while a block is written and while the Line's watch looks: neither crosses the other."""
        self._line: OutputLine | None = None
        self._ring: OutputRing | None = None
        self._resampler: StreamResampler | None = None
        self._controller: LatencyController | None = None
        self._watching = False
        """Whether this user holds the Lines' ``HoldWatch``."""
        self._retry = _Retry()
        self._playing = False
        self._block_frames = 0
        self._period = 0
        self._queued = 0
        """Frames written since the ring last started, while it does not play yet."""
        self._fill = 0
        """Frames the ring held at the last look (or, before it plays, ``_queued``)."""
        self._fill_bound = 0
        """Frames the ring holds at most now: what it held when last read, and what was written since."""
        self._peak_fill = 0
        """The most the ring held at a look since the producer's last long delay: its catch-up."""
        self._steer_fill = 0
        """Frames the ring held at the last look that came on time: what the rate controller holds."""
        self._looked_at = 0.0
        self._written = 0
        self._looked_written = 0
        self._idle_looks = 0
        self._fade = 1
        self._fade_at = 0
        self._refused = 0
        self._looked_refused = 0
        """``_refused`` at the last look: a catch-up may be refused before the look that sees the dropout."""
        self._ring_dropped = 0
        self._started_at = 0.0
        """When the ring last started to play (monotonic)."""
        self._started_fill = 0
        """``_written`` when the ring started, less what it held then (``_skip_start``)."""
        self.skipped_frames = 0
        """Frames of the flow's catch-up of its own start that were not queued (``START_SECONDS``)."""
        self._wrote_at = 0.0
        self._gaps: deque[tuple[float, float, float]] = deque()
        """The producer's long delays of the last ``drain_delay`` seconds: (when it wrote again,
        monotonic and ``time.time()``, seconds since the write before)."""
        self._rise_mono = 0.0
        """When the producer wrote again after the ``rise``'s delay (monotonic)."""
        self._delay_mono = 0.0
        """When the producer wrote again after the ``last_delay`` (monotonic)."""
        self._last_fill = 0
        """``_fill`` at the last write: what the buffer held before a delay that follows it."""
        self.last_delay: LatencyRise | None = None
        """The producer's delay the last dropout followed (``_note_dropout``), kept until another
        dropout's: a delay after the dropout, before its log line, does not take its place (#452)."""
        self._noted: tuple[LatencyRise, float] | None = None
        """The producer's longest delay since the Line's last look, and when it wrote again (monotonic)."""
        self._dry_waits = False
        """A look found the ring dry while the producer's longest delay still went on: the next delay
        noted is the dropout's."""
        self._dry_seen = False
        """The writer found the ring had run dry (``RingCounts.ran_dry``); the next look counts it."""
        self.rise: LatencyRise | None = None
        """The producer's delay that grew the buffer, while it holds it up or it drains."""
        self.longest_gap = 0.0
        """The producer's longest delay, in seconds between two writes, since the Line was taken."""
        self.target_frames = 0
        """Frames of the least latency: the ring starts playing once it holds them, and returns to them."""
        self.sample_rate = 0
        self.channels = 0
        self.stalls = 0
        """Times the ring stalled: empty with nothing written, it left the sum to start again."""
        self.late = 0
        """Looks that found the ring had run dry while it played."""
        self.dropped = 0
        """Blocks dropped while the device was not there."""
        self.waiting: str | None = None
        """Why the device is not there now, while blocks are dropped; ``None`` while it plays."""

    @property
    def running(self) -> bool:
        return self._line is not None

    @property
    def line(self) -> OutputLine | None:
        return self._line

    @property
    def playing(self) -> bool:
        """Whether the ring is in the sum the device plays."""
        return self._playing

    @property
    def latency(self) -> float | None:
        """The Minimum latency: the least latency heard, in seconds; ``None`` as little as it can."""
        return self._latency

    @property
    def lifted(self) -> bool:
        """Whether the least latency is above ``latency``: the device's own latency and a period take more.

        Never while the stream holds the Minimum latency itself, nor for ``None``.
        """
        line = self._line
        asked = self._asked_frames(line) if line is not None else None
        return asked is not None and self.target_frames > asked

    @property
    def depth(self) -> int:
        """Frames the ring held at the Line's last look: still to play."""
        return self._fill

    @property
    def dropped_frames(self) -> int:
        """Frames lost: the ring lacked them while it played (silence), or had no room for them."""
        return self._ring_dropped + self._refused

    @property
    def silent_frames(self) -> int:
        """Frames of silence the device played while the ring had run dry: the dropouts heard."""
        return self._ring_dropped

    @property
    def floor_ms(self) -> float:
        """Milliseconds a grown buffer holds beyond a hold: a device period and the flow's jitter."""
        return self._floor_frames() * 1000 / self.sample_rate if self.sample_rate else 0.0

    @property
    def shortest_hold(self) -> float:
        """Seconds the producer must write nothing for, to count as a hold: two blocks; 0 before the Line."""
        return 2 * self._block_frames / self.sample_rate if self.sample_rate else 0.0

    @property
    def longest_recent_delay(self) -> float:
        """Seconds of the producer's longest delay within the last ``drain_delay``; 0 without one."""
        since = self._clock() - self._drain_delay
        return max((gap for at, _, gap in list(self._gaps) if at >= since), default=0.0)

    @property
    def queue_ms(self) -> float:
        """Milliseconds of audio the ring held at the last look."""
        return self._fill * 1000 / self.sample_rate if self.sample_rate else 0.0

    @property
    def target_ms(self) -> float:
        """Milliseconds of the ring's least latency."""
        return self.target_frames * 1000 / self.sample_rate if self.sample_rate else 0.0

    @property
    def growth(self) -> float:
        """Seconds the buffer may grow above its least latency after a hold; 0 never."""
        return self._growth

    @property
    def drain_speed(self) -> float:
        """Seconds of grown buffer drained a second; 0 cuts it at once."""
        return self._drain_speed

    @property
    def drain_delay(self) -> float:
        """Seconds without a hold as long before the grown buffer drains."""
        return self._drain_delay

    @property
    def fixed(self) -> bool:
        """Whether the latency stays at its least: the buffer may not grow (``growth`` 0)."""
        return self._growth_frames() <= 0

    @property
    def ceiling_frames(self) -> int:
        """Frames the ring holds at most: its least latency and the growth; 0 before the Line.

        At least the least latency, its margin and a block, so a ring held at its least never
        skips in steady play; at most what the ring holds.
        """
        ring = self._ring
        if self._line is None or ring is None:
            return 0
        room = self._margin_frames() + self._block_frames
        return min(ring.capacity - LINE_BLOCK, self.target_frames + max(self._growth_frames(), room))

    @property
    def ceiling_ms(self) -> float:
        """Milliseconds the ring holds at most (``ceiling_frames``)."""
        return self.ceiling_frames * 1000 / self.sample_rate if self.sample_rate else 0.0

    @property
    def period_frames(self) -> int:
        """Frames of the device's last period; 0 until it played one."""
        return self._line.period_frames if self._line is not None else 0

    @property
    def grown(self) -> bool:
        """Whether the buffer grew: the ring's fill stands above its least latency and the margin.

        Never while the latency is ``fixed``.
        """
        return self._playing and not self.fixed and self._fill > self.target_frames + self._margin_frames()

    @property
    def seconds_back(self) -> float:
        """Seconds until the latency is back at its least, if no delay as long comes again.

        The rest of ``drain_delay`` since the longest recent delay, then the drain at
        ``drain_speed`` (``LatencyController.seconds_to``); at 0, the rest of the delay alone.
        """
        controller = self._controller
        if controller is None or not self.sample_rate:
            return 0.0
        now = self._clock()
        gaps = list(self._gaps)
        longest = max(gaps, key=lambda g: g[2], default=None)
        waiting = max(0.0, longest[0] + self._drain_delay - now) if longest is not None else 0.0
        if not self._drain_speed:
            return waiting
        excess = max(0, self._fill - self.target_frames - self._margin_frames()) / self.sample_rate
        return waiting + controller.seconds_to(excess)

    def write(self, block: AudioBlock) -> None:
        """Convert ``block`` and write it into the ring, taking the device's Line on the first call.

        Raises:
            Refusal: The first try finds the device cannot be used (not added, or it does not open).
        """
        line = self._line
        if line is not None and line.closed:
            self._detach(line.lost_text)
        if self._line is None and not self._attach(block):
            self.dropped += 1
            return
        with self._lock:
            gap = self._note_write(self._clock(), block.frames / block.sample_rate)
            self._last_fill = self._fill
            line, ring = self._line, self._ring
            resampler, controller = self._resampler, self._controller
            if line is None or ring is None or resampler is None or controller is None:
                return
            if gap and self._playing:
                self._peak_fill = 0
                self._pad_if_dry(line, ring)
                if self.fixed:  # the catch-up refills the ring to its least latency, no further
                    self._refill = round(gap * self.sample_rate) + self._block_frames
            trim = (
                controller.update(self._steer_fill, block.frames / block.sample_rate)
                if self._playing
                else 0.0
            )
            converted = resampler.process(block, trim)
            if converted is None:
                return
            planar = fit(converted.data, self.channels)
            if self._fade_at < self._fade:
                fading = min(planar.shape[1], self._fade - self._fade_at)
                planar = planar.copy()
                planar[:, :fading] *= fade_in_gains(self._fade_at, fading, self._fade)
                self._fade_at += fading
            frames = planar.shape[1]
            data = np.zeros((frames, line.channels), dtype=np.float32)
            data[:, : self.channels] = planar.T
            if self._playing:
                data = self._skip_start(data, self._clock())
                kept = self._within_ceiling(ring, data)
                self._refused += len(data) - len(kept)
                data = kept
                frames = len(data)
                if not frames:
                    return
            line.meter.note(data.T)
            written = ring.write(data)
            self._refused += frames - written
            self._written += written
            self._fill_bound += written
            if not self._playing:
                self._queued += written
                self._fill = self._queued
                if self._queued >= self.target_frames:
                    line.play(ring)
                    self._playing = True
                    self._steer_fill = self._queued
                    self._looked_at = self._started_at = self._clock()
                    self._started_fill = self._written - self._queued
                    controller.reset()

    def _skip_start(self, data: np.ndarray, now: float) -> np.ndarray:
        """Return what of ``data`` the ring takes within ``START_SECONDS`` of its start (lock held).

        The fill is estimated as written less what the device played at its rate since the start;
        what would raise it above the least latency, and the margin, is skipped. After a dropout
        the estimate is below the fill (the device played silence), so the catch-up is kept.
        """
        since = now - self._started_at
        controller = self._controller
        if since >= START_SECONDS or controller is None:
            return data
        fill = self._written - self._started_fill - since * self.sample_rate
        room = max(0, round(self.target_frames + self._margin_frames() - fill))
        if room >= len(data):
            return data
        self.skipped_frames += len(data) - room
        return data[:room]

    def _within_ceiling(self, ring: OutputRing, data: np.ndarray) -> np.ndarray:
        """Return what of ``data`` the ring takes without its fill passing ``ceiling_frames`` (lock held).

        The part of a catch-up that would raise the latency above the Maximum latency is skipped.
        The ring's fill is read only when what was written since it was last read could reach
        the ceiling; the device only takes from the ring meanwhile.
        """
        ceiling = self.ceiling_frames
        if self._refill > 0:
            self._refill -= len(data)
            ceiling = min(ceiling, self.target_frames + self._block_frames)
        if self._fill_bound + len(data) <= ceiling:
            return data
        counts = ring.counts()
        self._ring_dropped = counts.dropped_frames
        self._dry_seen = self._dry_seen or counts.ran_dry
        self._fill_bound = counts.fill
        room = max(0, ceiling - counts.fill)
        return data if room >= len(data) else data[:room]

    def set_latency(self, latency: float | None) -> None:
        """Make ``latency`` the least latency (seconds; ``None`` as little as the device allows).

        While it plays, the change applies at once: the ring starts again from empty and plays once
        it holds the new least latency, which is one dropout. On a stream that holds the Minimum
        latency itself, the stream's buffer changes when its Line opens again.
        """
        if latency is not None and latency < 0:
            raise ValueError(f"latency must not be negative, got {latency}")
        self._latency = latency
        failed: str | None = None
        with self._lock:
            line = self._line
            if line is not None and self._ring is not None:
                try:
                    self._take_target(line, self._least_frames(line))
                except (LineClosed, MemoryError) as exc:
                    failed = line.lost_text if isinstance(exc, LineClosed) else str(exc)
        if failed is not None:
            self._detach(failed)

    def set_growth(self, growth: float) -> None:
        """Make ``growth`` how far the buffer may grow (seconds above its least latency), at once.

        A buffer grown beyond it now is cut at once: the ring starts again from empty and plays
        once it holds its least latency, which is one dropout. So is a growth the ring cannot hold:
        a larger ring takes its place. A larger growth takes the next hold.
        """
        if growth < 0:
            raise ValueError(f"growth must not be negative, got {growth}")
        failed: str | None = None
        with self._lock:
            self._growth = growth
            line, ring = self._line, self._ring
            if line is not None and ring is not None:
                try:
                    if self._ring_frames(self.target_frames) > ring.capacity:
                        self._take_target(line, self.target_frames, new_ring=True)
                    elif self._playing and self._fill > self.ceiling_frames:
                        line.pause(ring)
                        self._restart()
                except (LineClosed, MemoryError) as exc:
                    failed = line.lost_text if isinstance(exc, LineClosed) else str(exc)
        if failed is not None:
            self._detach(failed)

    def set_drain_speed(self, speed: float) -> None:
        """Make ``speed`` the drain speed (seconds of grown buffer a second; 0 cuts it at once), at once."""
        if speed < 0:
            raise ValueError(f"speed must not be negative, got {speed}")
        with self._lock:
            self._drain_speed = speed
            if self._controller is not None:
                self._controller.glide = speed

    def set_drain_delay(self, seconds: float) -> None:
        """Make ``seconds`` the drain delay: how long without a hold as long before the buffer drains."""
        if seconds < 0:
            raise ValueError(f"seconds must not be negative, got {seconds}")
        with self._lock:
            self._drain_delay = seconds

    def look(self) -> int:
        """Read the ring's counts; return 1 when it ran dry while it played (``OutputUser``).

        On the Line's watch thread. A ring found empty with nothing written in ``STALL_LOOKS``
        looks in a row leaves the sum (``stalls``).
        """
        failed: str | None = None
        try:
            with self._lock:
                return self._look()
        except (LineClosed, MemoryError) as exc:
            line = self._line
            failed = line.lost_text if isinstance(exc, LineClosed) and line is not None else str(exc)
        self._detach(failed)
        return 0

    def _look(self) -> int:
        line, ring, controller = self._line, self._ring, self._controller
        if line is None or ring is None or controller is None:
            return 0
        counts = ring.counts()
        self._ring_dropped = counts.dropped_frames
        period = line.period_frames
        if period and period != self._period:
            self._period = period
            least = self._least_frames(line)
            # A longer period needs more; JACK's latency, one period, moves with it.
            if least != self.target_frames:
                self._take_target(line, least)
                return 0
        if not self._playing:
            return 0
        self._fill = self._fill_bound = counts.fill
        self._peak_fill = max(self._peak_fill, counts.fill)
        now = self._clock()
        if now - self._looked_at <= io_lines.WATCH_SECONDS + LATE_LOOK_SECONDS:
            self._steer_fill = counts.fill
        self._looked_at = now
        noted, self._noted = self._noted, None
        idle = counts.fill == 0 and self._written == self._looked_written
        self._looked_written = self._written
        self._idle_looks = self._idle_looks + 1 if idle else 0
        if self._idle_looks >= STALL_LOOKS:
            line.pause(ring)
            self._restart()
            self.stalls += 1
            self._note_dropout(now, noted)
            return 0
        holding = controller.target = self._held_target(now)
        controller.band = self._margin_frames() / self.sample_rate
        if not self._drain_speed and holding == self.target_frames and self.grown:
            # Drain speed 0: no delay as long came for the drain delay, so the grown part is cut.
            line.pause(ring)
            self._restart()
            return 0
        ran_dry, self._dry_seen = counts.ran_dry or self._dry_seen, False
        dropout = ran_dry and not idle
        if dropout:
            self._note_dropout(now, noted)
        refused, self._looked_refused = self._looked_refused, self._refused
        rise, delay = self.rise, self.last_delay
        if refused < self._refused:
            for delayed in (rise, delay):
                if delayed is not None:
                    delayed.over_growth = True
        for delayed, mono in ((rise, self._rise_mono), (delay, self._delay_mono)):
            if delayed is not None and now - mono < 1.0:  # the ticker may note the hold late
                delayed.held = max(delayed.held, self._lines.hold_watch.longest(mono - delayed.gap, mono))
        if dropout:
            self.late += 1
            return 1
        return 0

    def _note_dropout(self, now: float, noted: tuple[LatencyRise, float] | None) -> None:
        """Make the producer's delay the dropout just counted followed the ``last_delay`` (lock held).

        It is the longest of the delays noted since the look before (``noted``) and the one still
        going on, which the next write notes: after a hold of the whole program the watch may look
        before the producer writes again, and a graph that delivers late is found dry while it
        waits. A delay that comes later, the catch-up's jitter, is not the dropout's. Without
        either the ring ran dry with no hold, and ``last_delay`` stays the dropout's before.
        """
        going = now - self._wrote_at
        if going > self.shortest_hold and (noted is None or going > noted[0].gap):
            self._dry_waits = True
        elif noted is not None:
            self.last_delay, self._delay_mono = noted

    def close(self) -> None:
        """Give the Line back; the next ``write`` takes it again."""
        self._retry.reset()
        self._detach(None)

    def _note_write(self, now: float, block_seconds: float) -> float:
        """Note the time since the last write; return it when it was long (the producer's delay), else 0.

        Lock held. A delay longer than any of the last ``drain_delay`` seconds becomes the ``rise``;
        one a look waits for (``_note_dropout``) becomes the ``last_delay``.
        """
        wrote_at, self._wrote_at = self._wrote_at, now
        gap = now - wrote_at if wrote_at else 0.0
        if gap <= 2 * block_seconds:
            return 0.0
        self.longest_gap = max(self.longest_gap, gap)
        while self._gaps and self._gaps[0][0] < now - self._drain_delay:
            self._gaps.popleft()
        held = self._lines.hold_watch.longest(now - gap, now)
        buffer = self._last_fill / self.sample_rate if self.sample_rate else 0.0
        delay = LatencyRise(time.time(), gap=gap, held=held, buffer=buffer)
        if self._noted is None or gap >= self._noted[0].gap:
            self._noted = (delay, now)
        if self._dry_waits:
            self._dry_waits = False
            self.last_delay, self._delay_mono = delay, now
        if all(gap >= recent for _, _, recent in self._gaps):
            self.rise = delay
            self._rise_mono = now
        self._gaps.append((now, time.time(), gap))
        return gap

    def _pad_if_dry(self, line: OutputLine, ring: OutputRing) -> None:
        """After a delay, put the floor's silence in front of the catch-up if the ring ran dry (lock held).

        The ring then holds the delay and the floor, so another delay as long plays clean; the
        silence joins the dropout's own, so it stays one dropout.
        """
        counts = ring.counts()
        self._ring_dropped = counts.dropped_frames
        self._dry_seen = self._dry_seen or counts.ran_dry
        self._fill_bound = counts.fill
        if counts.fill or self.fixed:
            return
        silence = np.zeros((self._floor_frames(), line.channels), dtype=np.float32)
        written = ring.write(silence)
        self._written += written
        self._fill_bound += written

    def _held_target(self, now: float) -> int:
        """Return the frames the rate controller holds the ring at now.

        The least latency, or the producer's longest delay of the last ``drain_delay`` seconds and
        the floor, at most the ceiling less the floor (a ring held there takes each block without
        skipping), and at most what the catch-up brought: a source that skipped its backlog (a
        clock more than ``RESYNC_AFTER`` behind) leaves nothing to hold, and the ring is not
        stretched up towards the hold. Forgets a ``rise`` the latency is back down from.
        """
        recent = max((gap for at, _, gap in self._gaps if at >= now - self._drain_delay), default=0.0)
        if not recent and self.rise is not None and not self.grown:
            self.rise = None
        if not recent:
            return self.target_frames
        held = round(recent * self.sample_rate) + self._floor_frames()
        most = min(self.ceiling_frames - self._floor_frames(), self._peak_fill)
        return max(self.target_frames, min(held, most))

    def _period_frames(self) -> int:
        """Frames of a device period, or of a block where that is longer: the least a ring holds."""
        return max(self._block_frames, self._period)

    def _floor_frames(self) -> int:
        """Frames a raised ring holds beyond the producer's delay: a period, and the jitter."""
        return self._period_frames() + round(JITTER_SECONDS * self.sample_rate)

    def _margin_frames(self) -> int:
        return round(RAISED_MARGIN_SECONDS * self.sample_rate) + self._period

    def _asked_frames(self, line: OutputLine) -> int | None:
        """Frames the ring holds for ``latency`` on ``line``: it less the device's own latency.

        ``None`` for ``None`` (as little as the device allows), and where the stream holds the
        Minimum latency itself.
        """
        if self._latency is None or line.holds_buffer:
            return None
        return round((self._latency - line.device_latency) * line.sample_rate)

    def _least_frames(self, line: OutputLine) -> int:
        """Frames of the least latency on ``line``: ``_asked_frames``, and at least a period.

        Where the stream holds the Minimum latency itself, a period and the jitter.
        """
        if line.holds_buffer:
            return self._floor_frames()
        asked = self._asked_frames(line)
        return self._period_frames() if asked is None else max(self._period_frames(), asked)

    def _growth_frames(self) -> int:
        """Frames the buffer may grow above its least latency: ``growth``; 0 before the Line."""
        return round(self._growth * self.sample_rate)

    def _ring_frames(self, target: int) -> int:
        """Frames of a ring whose least latency is ``target``: that, the growth and room, or more."""
        least = round(OUTPUT_RING_SECONDS * self.sample_rate)
        room = max(self._growth_frames(), RING_HEADROOM_BLOCKS * self._block_frames)
        return max(least, target + room + RING_HEADROOM_BLOCKS * self._block_frames) + LINE_BLOCK

    def _take_target(self, line: OutputLine, target: int, *, new_ring: bool = False) -> None:
        """Make ``target`` the least latency at once (lock held); ``new_ring``: even the same one.

        A playing ring starts again from empty; one still filling keeps what it holds. A ring too
        small for the target and the growth is replaced.

        Raises:
            LineClosed: A larger ring was needed, and the Line closed.
            MemoryError: A larger ring was needed, and cannot be made.
        """
        ring = self._ring
        if ring is None or (target == self.target_frames and not new_ring):
            return
        size = self._ring_frames(target)
        restart = self._playing or size > ring.capacity
        if size > ring.capacity:
            self._ring = None
            line.drop(ring)
            ring = self._ring = line.ring(size)
        elif self._playing:
            line.pause(ring)
        self.target_frames = target
        self._controller = self._new_controller(target)
        if restart:
            self._restart()

    def _new_controller(self, target: int) -> LatencyController:
        return LatencyController(target, self.sample_rate, glide=self._drain_speed)

    def _attach(self, block: AudioBlock) -> bool:
        """Take the Line and a ring on it; return whether this user writes into it now.

        Raises:
            Refusal: On the first try only: the device cannot be used.
        """
        if not self._retry.due(self._lines):
            return False
        first = self._retry.first
        self._retry.tried(self._lines)
        try:
            line = self._lines.take_output(self._resolve(), self, self._latency)
        except DeviceAbsent as exc:
            self.waiting = exc.message
            return False
        except Refusal as exc:
            if first:
                raise
            self.waiting = exc.message
            return False
        with self._lock:
            self.sample_rate = rate = line.sample_rate
            self._block_frames = max(1, round(block.frames * rate / block.sample_rate))
            self._period = 0
            target = self._least_frames(line)
            reason: str | None = None
            try:
                ring = line.ring(self._ring_frames(target))
            except (LineClosed, MemoryError) as exc:
                reason = line.lost_text if isinstance(exc, LineClosed) else str(exc)
            else:
                self.channels = max(1, min(max(block.channels, 2), line.channels))
                self.target_frames = target
                self._resampler = StreamResampler(rate)
                self._controller = self._new_controller(target)
                self._fade = max(1, round(rate * FADE_SECONDS))
                self._ring = ring
                self._line = line
                self._restart()
                self._wrote_at = 0.0
                self._gaps.clear()
                self.rise = self.last_delay = None
                self._noted, self._dry_waits = None, False
                self.longest_gap = 0.0
        if reason is not None:
            line.remove_user(self)
            self.waiting = reason
            return False
        if not self._watching:
            self._watching = True
            self._lines.hold_watch.acquire()
        self.waiting = None
        return True

    def _restart(self) -> None:
        """Start the ring again from empty: it plays once it holds its least latency, fading in."""
        self._playing = False
        self._queued = self._fill = self._fill_bound = 0
        self._idle_looks = 0
        self._fade_at = 0
        self.rise = None
        if self._controller is not None:
            self._controller.reset()

    def _detach(self, reason: str | None) -> None:
        with self._lock:
            line, ring = self._line, self._ring
            self._line = self._ring = None
            self._resampler = self._controller = None
            self._playing = False
            self._fill = 0
            self.rise = None
            watching, self._watching = self._watching, False
        if watching:
            self._lines.hold_watch.release()
        self.waiting = reason
        if line is not None:
            if ring is not None:
                line.drop(ring)
            line.remove_user(self)


#: The input channels to record: ``None`` all of them, a count the first ones, a sequence those
#: (counted from 0).
ChannelChoice = int | Sequence[int] | None
#: Seconds of audio each user's input queue holds while the flow runs behind: as much as the C
#: callback's ring, which the reader hands on at once after the program held the interpreter.
QUEUE_SECONDS = RING_SECONDS
#: Fewest blocks an input queue holds, however long they are.
MIN_QUEUE_BLOCKS = 8
#: Seconds ``DeviceInput.read`` waits before it looks again whether the input was closed.
READ_POLL_SECONDS = 0.1


class DeviceInput:
    """Records blocks from an input device through the device's Line; ``read`` returns them in order.

    The device's clock paces the blocks. The Line's callback puts each block in this user's queue,
    which holds about ``QUEUE_SECONDS`` of audio; a block that finds it full is lost and counted
    in ``lost``. ``overflows`` counts the times the device itself lost input because the program
    held the interpreter too long, and ``missed_frames`` the input it never delivered, by its
    clock. ``read`` picks the channels, converts the rate and cuts the blocks to ``block_size``,
    on the reading thread.

    ``sample_rate`` is the device's own when ``None``; another is converted. ``channels`` (a
    ``ChannelChoice``) is all of the device's when ``None``; a count more than the device has
    records all of them. Named channels are recorded in the order given.

    While the device is not there (not plugged in, or its Line closed when it went away), ``read``
    waits, ``waiting`` says why and ``on_wait`` is told; it takes the Line again after a change of
    the devices, or every ``RETRY_SECONDS``.

    Args:
        device: The device to open when ``resolve`` is not given: a name, an index, ``None`` the
            default.
        sample_rate: The rate of the blocks; ``None`` the device's.
        channels: The channels to record (``ChannelChoice``).
        block_size: Frames of each block.
        backend: The backend of a Line of this user alone (``own_lines``), when ``lines`` is not given.
        lines: The Lines to take the device's from: the app's, shared with every other user.
        resolve: Returns the device to open now (``Resolve``).
        on_wait: Called with the reason, on the reading thread, when the device goes away.
    """

    def __init__(
        self,
        device: str | int | None = None,
        sample_rate: int | None = None,
        channels: ChannelChoice = None,
        block_size: int = 256,
        backend: InputBackend | None = None,
        *,
        lines: Lines | None = None,
        resolve: Resolve | None = None,
        on_wait: Callable[[str], None] | None = None,
    ) -> None:
        if block_size <= 0:
            raise ValueError(f"block_size must be positive, got {block_size}")
        self._device = device
        self._resolve: Resolve = resolve or (lambda: device)
        self._requested_rate = sample_rate
        self._requested_channels = channels
        self.block_size = block_size
        self._lines = lines or own_lines(input_backend=backend)
        self._on_wait = on_wait
        self._line: InputLine | None = None
        self._queue: queue.Queue[np.ndarray] = queue.Queue(maxsize=MIN_QUEUE_BLOCKS)
        self._pending: deque[AudioBlock] = deque()
        self._reblocker = Reblocker(block_size)
        self._resampler: StreamResampler | None = None
        self._retry = _Retry()
        self._closed = threading.Event()
        self._overflow_base = 0
        self._missed_base = 0
        self.sample_rate = 0
        self.channels = 0  # channels of each block
        self.device_channels = 0  # channels the device delivers
        self.selected: tuple[int, ...] | None = None  # the channels kept, when not the first ones
        self._keep: slice | list[int] | None = None
        self.lost = 0
        self.waiting: str | None = None
        """Why the device is not there now, while ``read`` waits; ``None`` while it records."""

    @property
    def running(self) -> bool:
        return self._line is not None

    @property
    def line(self) -> InputLine | None:
        return self._line

    @property
    def latency(self) -> float:
        """Seconds from the device's input to the callback; 0 while not recording."""
        return self._line.latency if self._line is not None else 0.0

    @property
    def block_frames(self) -> int:
        """Frames of the last block the device delivered."""
        return self._line.block_frames if self._line is not None else 0

    @property
    def c_callback(self) -> bool | None:
        """Whether the device's callback is C's rather than Python's; ``None`` while not recording."""
        return self._line.c_callback if self._line is not None else None

    @property
    def overflows(self) -> int:
        return self._line.overflows - self._overflow_base if self._line is not None else 0

    @property
    def missed_frames(self) -> int:
        """Input frames the device never delivered since this user took its Line, at its rate."""
        return self._line.missed_frames - self._missed_base if self._line is not None else 0

    @property
    def missed_seconds(self) -> float:
        """``missed_frames`` in seconds; 0 while not recording."""
        line = self._line
        return self.missed_frames / line.sample_rate if line is not None and line.sample_rate else 0.0

    def open(self) -> None:
        """Take the device's Line, or wait for the device when it is not there (``waiting``).

        Raises:
            Refusal: The device cannot be used (not added, it does not open, or channels named that
                it does not have).
        """
        self._closed.clear()
        self.lost = 0
        self._retry.reset()
        self._attach()

    def read(self) -> AudioBlock | None:
        """Wait for the next block; ``None`` once the input is closed."""
        while not self._closed.is_set():
            if self._pending:
                return self._pending.popleft()
            line = self._line
            if line is None:
                if not (self._retry.due(self._lines) and self._attach()):
                    self._closed.wait(READ_POLL_SECONDS)
                continue
            if line.closed:
                self._detach(line.lost_text)
                continue
            try:
                data = self._queue.get(timeout=READ_POLL_SECONDS)
            except queue.Empty:
                continue
            self._convert(data, line.sample_rate)
        return None

    def put(self, data: np.ndarray) -> None:
        """Queue one block of the Line (``InputUser``): on the device's thread, never waiting."""
        try:
            self._queue.put_nowait(data)
        except queue.Full:
            self.lost += 1

    def close(self) -> None:
        self._closed.set()
        line, self._line = self._line, None
        if line is not None:
            line.remove_user(self)

    def _attach(self) -> bool:
        """Take the Line; return whether this user records from it now.

        Raises:
            Refusal: On the first try only: the device cannot be used.
        """
        first = self._retry.first
        self._retry.tried(self._lines)
        line: InputLine | None = None
        try:
            line = self._lines.take_input(self._resolve(), self)
            self._choose_channels(line.channels)
        except DeviceAbsent as exc:
            self._wait(exc.message)
            return False
        except Refusal as exc:
            if line is not None:
                line.remove_user(self)
            if first:
                raise
            self._wait(exc.message)
            return False
        self.device_channels = line.channels
        self.sample_rate = self._requested_rate or line.sample_rate
        self._resampler = StreamResampler(self.sample_rate) if self.sample_rate != line.sample_rate else None
        self._reblocker.reset()
        self._queue.maxsize = max(MIN_QUEUE_BLOCKS, math.ceil(QUEUE_SECONDS * line.sample_rate / LINE_BLOCK))
        self._overflow_base = line.overflows
        self._missed_base = line.missed_frames
        self._line = line
        self.waiting = None
        return True

    def _detach(self, reason: str) -> None:
        line, self._line = self._line, None
        if line is not None:
            line.remove_user(self)
        self._pending.clear()
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break
        self._wait(reason)

    def _wait(self, reason: str) -> None:
        changed = reason != self.waiting
        self.waiting = reason
        if changed and self._on_wait is not None:
            self._on_wait(reason)

    def _convert(self, data: np.ndarray, rate: int) -> None:
        """Turn one block of the Line into this user's blocks: its channels, its rate, its size."""
        planar = data if self._keep is None else data[self._keep]
        block: AudioBlock | None = AudioBlock(np.ascontiguousarray(planar), rate)
        if self._resampler is not None and block is not None:
            block = self._resampler.process(block)
        if block is not None:
            self._pending.extend(self._reblocker.push(block))

    def _choose_channels(self, max_channels: int) -> None:
        """Set the channels of each block from the choice, of the ``max_channels`` the device has.

        Raises:
            Refusal: Channels named that the device does not have.
        """
        choice = self._requested_channels
        if choice is None or isinstance(choice, int):
            self.channels = max(1, min(choice or max_channels, max_channels))
            self.selected = None
            self._keep = None if self.channels == max_channels else slice(0, self.channels)
            return
        wanted = tuple(choice)
        if not wanted or min(wanted) < 0:
            raise Refusal(f"Cannot record channels {channel_text(wanted)}: channels count from 1.")
        if max(wanted) >= max_channels:
            raise Refusal(
                f"Cannot record channels {channel_text(wanted)}: the device has {max_channels} input "
                f"channel{'s' if max_channels != 1 else ''}."
            )
        self.channels = len(wanted)
        if wanted == tuple(range(len(wanted))):  # the first ones
            self.selected = None
            self._keep = None if self.channels == max_channels else slice(0, self.channels)
            return
        self.selected = wanted
        consecutive = wanted == tuple(range(wanted[0], wanted[0] + len(wanted)))
        self._keep = slice(wanted[0], wanted[-1] + 1) if consecutive else list(wanted)


def channel_text(channels: Sequence[int]) -> str:
    """Write channels counted from 0 as the user counts them, from 1: ``(3, 4, 5)`` is ``4–6``."""
    runs: list[list[int]] = []
    for number in (c + 1 for c in channels):
        if runs and number == runs[-1][-1] + 1:
            runs[-1].append(number)
        else:
            runs.append([number])
    return ", ".join(str(run[0]) if len(run) == 1 else f"{run[0]}–{run[-1]}" for run in runs)


def input_channel_count(device: str | None) -> int:
    """Return the channels the input entry ``device`` delivers (``None``: System default); 0 if unknown."""
    entries, default = sound_system().entries("input")
    entry = default if device is None or device == DEFAULT_DEVICE else find(device, entries)
    if entry is None:
        return 0
    return entry.channels if entry.channels > 0 else entry.reported
