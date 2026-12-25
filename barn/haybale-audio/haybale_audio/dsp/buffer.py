"""A jitter buffer that turns blocks of any rate and size into frames at a fixed rate."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

import numpy as np

from haybale_audio.dsp.channels import fit
from haybale_audio.dsp.fifo import FrameFifo
from haybale_audio.dsp.resample import DriftController, Glide, StreamResampler
from haybale_audio.value import AudioBlock

FADE_SECONDS = 0.005
"""Length of the fade-in at each playback start and of the ramp to silence where the queue runs dry."""
JITTER_SECONDS = 0.020
"""Seconds of the flow's jitter a grown buffer holds beyond a wait and a block: Device Out's ring
beyond the producer's delay and a period (spikes S2b, S7), and the fallback's ring beyond a period
(``OutputLine.holds_buffer``); an Audio Mixer input beyond a wait for a tick and a block."""
CATCH_UP_SECONDS = 1.0
"""Seconds of reads after a ``skip`` in which the producer's catch-up is skipped too, so a part of it
that comes late is not kept either."""
BAND_BLOCKS = 2
"""Blocks the queue may stand above its held depth before a skip cuts it, or below it at the end of a
skip's window before it refills: the jitter of a consumer that reads a block per tick."""


def fade_in_gains(start: int, frames: int, length: int) -> np.ndarray:
    """Gains 0 to 1 of a raised-cosine fade of ``length`` frames, for ``frames`` frames from ``start``."""
    position = np.arange(start + 1, start + frames + 1, dtype=np.float32)
    return (0.5 - 0.5 * np.cos(np.pi * np.minimum(position / length, 1.0))).astype(np.float32)


@dataclass(frozen=True)
class Refill:
    """How a ``PullBuffer`` played again after it ran dry or refilled, for the log; in frames at its rate.

    Attributes:
        silent: Frames of silence it played: the dropout, or the refill.
        wait: Frames of the consumer's wait that made it run dry; 0 when no wait did (the producer
            stopped, or came late on its own).
        held: Frames it held when that wait came; 0 without one.
        kept: Frames it holds as it plays again: its prefill, or more where it grew.
        below: Frames it stood below its held depth at the end of a skip's window, where it played
            silence to refill; 0 after a dry.
    """

    silent: int
    wait: int
    held: int
    kept: int
    below: int = 0


class PullBuffer:
    """Queues blocks written by a producer and hands out frames to a consumer that pulls at its own pace.

    Blocks are converted to ``sample_rate`` and fitted to ``channels``. The drift controller adjusts
    the conversion ratio to hold the queue at its held depth: ``prefill_blocks`` blocks of
    ``block_frames`` frames (``target``) until it grows, so the producer's and the consumer's clocks
    may differ slightly. ``read`` returns ``None`` until the prefill is queued, and again after the
    queue runs dry. The first playback starts at the prefill depth: audio queued beyond it is dropped.

    **It follows the load, as Device Out's ring does.** The consumer tells it when it waited before
    a read (``note_wait``): the program held it, then it reads what it owes back to back. When the
    queue runs dry within such a catch-up, the producer's catch-up comes after it: the buffer keeps
    it, up to ``growth`` seconds above the prefill, and plays a block and ``JITTER_SECONDS`` more
    of silence first (joining the dropout's own). It has grown by the wait, and waits as long play
    clean. It holds the longest wait of the last ``drain_delay`` seconds of reads and that floor, at
    most what it grew to; once no wait came for that long, it drains back to its prefill at
    ``drain_speed`` seconds a second, by playing that much faster (``Glide``), or at 0 it is cut
    back at once. A growth of 0 never grows: each playback start keeps the prefill alone. A queue
    that ran dry with no wait (the producer stopped, or came late on its own) starts again at its
    held depth. Each start after a dry or a refill is ``last_refill``.

    **A skipped wait.** When the consumer skipped the reads it owed (``skip``), the producer's
    catch-up is skipped too: for ``CATCH_UP_SECONDS`` of reads, whatever stands above the held depth
    is cut, counted in ``skipped``, so the wait does not stay as latency. At the end of that window,
    a queue that stands more than ``BAND_BLOCKS`` below its held depth (the producer skipped more
    than the consumer) plays silence until it holds that depth again, counted in ``refilled``: one
    short gap now, in place of a dropout at the next wait. It is not a dry: ``restarts`` stays.

    Neither edge steps: each playback start fades in over ``FADE_SECONDS``, and where the queue runs
    dry, or is cut, the last frame played ramps to silence over the same time, so a source that
    starts or stops mid-waveform does not click.

    ``write`` and ``read`` may run on different threads; ``note_wait`` and ``skip`` on the reader's.

    Args:
        sample_rate: The rate it hands out frames at.
        channels: The channels it hands out.
        block_frames: Frames of one read.
        prefill_blocks: Blocks queued before playback starts: the least it holds.
        growth: Seconds it may grow above the prefill after a wait; 0 never.
        drain_speed: Seconds of grown buffer drained a second; 0 cuts it at once.
        drain_delay: Seconds of reads without a wait before the grown buffer drains.
    """

    def __init__(
        self,
        sample_rate: int,
        channels: int,
        block_frames: int,
        prefill_blocks: int = 4,
        *,
        growth: float = 0.0,
        drain_speed: float = 0.0,
        drain_delay: float = 0.0,
    ) -> None:
        if prefill_blocks <= 0 or block_frames <= 0:
            raise ValueError(
                f"prefill_blocks and block_frames must be positive, got {prefill_blocks} and {block_frames}"
            )
        if min(growth, drain_speed, drain_delay) < 0:
            raise ValueError(
                f"growth, drain_speed and drain_delay must not be negative, got {growth}, "
                f"{drain_speed} and {drain_delay}"
            )
        self.sample_rate = sample_rate
        self.channels = channels
        self.target = block_frames * prefill_blocks
        self.ceiling = self.target + round(growth * sample_rate)
        """Frames it holds at most as it plays again after a wait: its prefill and the growth."""
        self.restarts = 0  # times the queue ran dry
        self.skipped = 0
        """Frames of the producer's catch-up cut after a ``skip``."""
        self.refilled = 0
        """Frames of silence played to refill the held depth at the end of a skip's window."""
        self.last_refill: Refill | None = None
        """How it last played again after it ran dry or refilled; ``None`` until it did."""
        # Room for the device's own buffer to fill while the prefill is queued, and for the growth.
        self._fifo = FrameFifo(channels, max(self.target * 4, sample_rate) + self.ceiling - self.target)
        self._resampler = StreamResampler(sample_rate)
        self._drift = DriftController(self.target)
        self._glide = Glide(drain_speed)
        self._block = block_frames
        self._band = BAND_BLOCKS * block_frames
        self._floor = block_frames + round(JITTER_SECONDS * sample_rate)
        self._drain_delay = round(drain_delay * sample_rate)
        self._read = 0
        """Frames read so far: the buffer's time, which stands still while the consumer waits."""
        self._waits: deque[tuple[int, int]] = deque()
        """The consumer's waits of the last ``drain_delay``: (``_read`` when it came, frames)."""
        self._catching_up: list[tuple[int, int, int]] = []
        """The consumer's waits whose catch-up may still run: (``_read`` when it came, frames,
        frames queued then). A catch-up under load is not back to back, and its gaps are waits too."""
        self._grown_to = 0
        """Frames it held as it played again after its last growth; 0 while at its prefill."""
        self._grown_before = 0
        """``_grown_to`` when the last wait came: what a ``skip`` goes back to."""
        self._skip_until = 0
        """``_read`` where a skip's window ends."""
        self._held = self.target
        """Frames the drift controller holds the queue at, as of the last read."""
        self._dry_wait = 0
        """Frames of the wait that made the queue run dry; 0 when none did."""
        self._dry_held = 0
        """Frames queued when that wait came."""
        self._silent = 0
        """Frames of silence read since the queue ran dry."""
        self._pad = 0
        """Frames of silence still to play before it plays again with a catch-up."""
        self._below = 0
        """Frames it stood below its held depth where a refill began; 0 while none runs."""
        self._started = False
        self._playing = False
        self._fade = max(1, round(sample_rate * FADE_SECONDS))
        self._fade_in_at = self._fade  # frames of the current fade-in played; the fade is done
        self._last = np.zeros((channels, 1), dtype=np.float32)  # the last frame played
        self._tail_from = np.zeros((channels, 1), dtype=np.float32)  # the frame the ramp starts from
        self._tail_at = self._fade  # frames of the ramp to silence played; no ramp runs

    @property
    def depth(self) -> int:
        """Frames queued."""
        return self._fifo.depth

    @property
    def overruns(self) -> int:
        """Frames dropped because the queue was full."""
        return self._fifo.overruns

    @property
    def playing(self) -> bool:
        return self._playing

    @property
    def held(self) -> int:
        """Frames the queue is held at, as of the last read: the prefill, or more while it is grown."""
        return self._held

    @property
    def grown(self) -> bool:
        """Whether it grew after a wait and is not yet back at its prefill."""
        return self._grown_to > 0

    def ready(self, frames: int) -> bool:
        """Return whether ``read(frames)`` would return ``frames`` frames of queued audio."""
        needed = frames if self._playing else max(frames, self._needed())
        return self._fifo.depth >= needed

    def note_wait(self, seconds: float) -> None:
        """Note that the consumer waited ``seconds`` since its last read: it may read what it owes now."""
        frames = round(seconds * self.sample_rate)
        self._catching_up = [*self._still_catching_up(), (self._read, frames, self._fifo.depth)]
        self._grown_before = self._grown_to
        self._waits.append((self._read, frames))
        self._forget_waits()

    def skip(self) -> None:
        """Skip the producer's catch-up of the wait just noted: the consumer skipped its own.

        For ``CATCH_UP_SECONDS`` of reads, what stands above the held depth is cut, and it does not
        grow by that wait.
        """
        self._skip_until = self._read + round(CATCH_UP_SECONDS * self.sample_rate)
        self._grown_to = self._grown_before
        self._catching_up = []
        self._dry_wait = self._pad = 0

    def write(self, block: AudioBlock) -> None:
        trim = 0.0
        if self._playing:
            depth = self._fifo.depth
            self._drift.target_depth = self._held
            trim = self._drift.update(depth)
            excess = (depth - self._held - self._band) / self.sample_rate
            speed = self._glide.update(excess, block.frames / block.sample_rate)
            if speed > 0:
                trim = max(trim, speed)
        converted = self._resampler.process(block, trim)
        if converted is not None:
            self._fifo.push(fit(converted.data, self.channels))

    def read(self, frames: int) -> np.ndarray | None:
        """Return (channels, ``frames``) float32, or ``None`` while the prefill is not queued.

        A read that finds fewer frames than asked ends with the ramp to silence, and playback waits for
        the prefill again. While it waits, reads return the rest of the ramp, then ``None``.
        """
        self._read += frames
        self._held = self._held_depth()
        if self._window_ends() and self._playing and self._fifo.depth < self._held - self._band:
            self._refill()
        if not self._playing and not self._start(frames):
            if self._started:
                self._silent += frames
            ramp = self._tail(frames)
            self._last = ramp[:, -1:].copy() if ramp is not None else np.zeros_like(self._last)
            return ramp
        held = self._held
        if self._fifo.depth > held + self._band and (self._skipping or self._cut_back(held)):
            before = self._fifo.depth
            self._fifo.keep_newest(held)
            if self._skipping:
                self.skipped += before - held
            self._tail_from, self._tail_at, self._fade_in_at = self._last, 0, 0  # cross-fade the cut
        before = self._fifo.underruns
        out = self._fifo.pop(frames)
        filled = frames - (self._fifo.underruns - before)
        if self._fade_in_at < self._fade:
            fading = min(filled, self._fade - self._fade_in_at)
            out[:, :fading] *= fade_in_gains(self._fade_in_at, fading, self._fade)
            self._fade_in_at += fading
        ramp = self._tail(frames)  # a ramp still running from before this playback start
        if ramp is not None:
            out += ramp
        if filled < frames:
            self._ran_dry(frames - filled)
            # The new ramp takes over from the last frame played, a running ramp included.
            self._tail_from = out[:, filled - 1 : filled].copy() if filled else self._last
            self._tail_at = 0
            out[:, filled:] = self._tail(frames - filled)
        self._last = out[:, -1:].copy()
        return out

    @property
    def _skipping(self) -> bool:
        return self._read < self._skip_until

    def _window_ends(self) -> bool:
        """Return whether this read is the first after a skip's window, and forget the window."""
        if not self._skip_until or self._skipping:
            return False
        self._skip_until = 0
        return True

    def _refill(self) -> None:
        """Play silence from this read until the queue holds its held depth again; ramp to it."""
        self._below = self._held - self._fifo.depth
        self._playing = False
        self._silent = 0
        self._tail_from, self._tail_at = self._last, 0

    def _needed(self) -> int:
        """Return the frames to queue before it plays: the prefill, or the held depth while it refills."""
        return max(self.target, self._held) if self._below else self.target

    def _cut_back(self, held: int) -> bool:
        """Whether a drain speed of 0 cuts the grown part now: no wait came for the drain delay."""
        return not self._glide.speed and self.grown and held == self.target

    def _start(self, frames: int) -> bool:
        """Start playing if the queue holds what it needs (``_needed``); return whether it plays now.

        After a dry that a wait caused, it first plays the pad's silence, then keeps the catch-up up
        to the ceiling: it has grown. Otherwise it keeps its held depth.
        """
        depth = self._fifo.depth
        if depth < self._needed():
            return False
        growing = self._dry_wait > 0 and self.ceiling > self.target and not self._skipping
        if growing and self._pad > 0:
            self._pad -= frames
            return False
        kept = min(depth, self.ceiling) if growing else min(depth, self._held)
        # Playback starts from the depth it holds: audio queued beyond it would only be drained by
        # the drift controller, slowly and with an overshoot.
        self._fifo.keep_newest(kept)
        if growing:
            self._grown_to = kept
            self._held = self._held_depth()
        if self._started:
            wait = self._dry_wait
            held = self._dry_held if wait else 0
            self.last_refill = Refill(self._silent, wait, held, kept, self._below)
            if self._below:
                self.refilled += self._silent
        self._drift.reset()
        self._glide.reset()
        self._started = self._playing = True
        self._dry_wait = self._silent = self._pad = self._below = 0
        self._fade_in_at = 0
        return True

    def _ran_dry(self, silent: int) -> None:
        """The queue ran dry in a read that lacked ``silent`` frames: playback waits for the prefill."""
        self.restarts += 1
        self._playing = False
        self._silent = silent
        # Within the catch-up of a wait the consumer reads what it owes: the longest wait whose
        # catch-up still runs made it run dry, and the producer's catch-up comes after.
        waits = self._still_catching_up()
        if waits:
            _, self._dry_wait, self._dry_held = max(waits, key=lambda wait: wait[1])
            self._pad = self._floor

    def _still_catching_up(self) -> list[tuple[int, int, int]]:
        """Return the waits whose catch-up may still run: read no more than they owe, and a block."""
        return [w for w in self._catching_up if self._read - w[0] <= w[1] + self._block]

    def _held_depth(self) -> int:
        """Return the frames to hold the queue at now; forget a growth it is back from.

        The prefill, or, while it is grown, the longest wait of the last drain delay and the floor,
        at most what it grew to.
        """
        if not self._grown_to:
            return self.target
        self._forget_waits()
        recent = max((frames for _, frames in self._waits), default=0)
        if recent:
            return max(self.target, min(recent + self._floor, self._grown_to))
        if self._fifo.depth <= self.target + self._band:
            self._grown_to = 0
        return self.target

    def _forget_waits(self) -> None:
        since = self._read - self._drain_delay
        while self._waits and self._waits[0][0] < since:
            self._waits.popleft()

    def _tail(self, frames: int) -> np.ndarray | None:
        """The next ``frames`` of the ramp to silence, ``None`` when none runs."""
        if self._tail_at >= self._fade:
            return None
        gains = 1.0 - fade_in_gains(self._tail_at, frames, self._fade)
        self._tail_at = min(self._fade, self._tail_at + frames)
        return self._tail_from * gains
