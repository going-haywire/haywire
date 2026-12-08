"""Output rings in Python, summed by a mixer: what a stream plays where its callback is not C's.

Each Device Out writes into a ring of its own (``OutputRing``), and the stream plays the sum of
the rings it plays (``OutputStream.play``). haywire-audiocore's C mixer does this on the device's
thread (``rt_streams.RtOutput``). ``PyMixer`` and ``PyRing`` do the same in Python, for the
streams whose callback or writer is Python's: JACK's process callback, PortAudio's blocking
fallback where haywire-audiocore has no wheel, and the tests' fake streams. They count as the C
library does (``RingCounts``).
"""

from __future__ import annotations

import threading
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class RingCounts:
    """What an output ring counted, read at one look.

    Attributes:
        fill: Frames the ring holds, still to play.
        dropped_frames: Frames the ring lacked once something had played; they played as silence.
            Only grows.
        ran_dry: Whether the ring ran dry, after something had played, since the last look.
    """

    fill: int = 0
    dropped_frames: int = 0
    ran_dry: bool = False


class PyRing:
    """One user's ring of interleaved float32 frames, read by a ``PyMixer``.

    Implements ``OutputRing``. ``write`` and the mixer's read may run on different threads.

    Args:
        channels: Interleaved channels.
        capacity: Frames the ring holds at most.
    """

    def __init__(self, channels: int, capacity: int) -> None:
        if channels <= 0 or capacity <= 0:
            raise ValueError(f"channels and capacity must be positive, got {channels} and {capacity}")
        self.channels = channels
        self.capacity = capacity
        self._data = np.zeros((capacity, channels), dtype=np.float32)
        self._lock = threading.Lock()
        self._start = 0
        self._fill = 0
        self._played = False
        self._ran_dry = False
        self._dropped = 0

    def write(self, data: np.ndarray) -> int:
        """Queue ``data`` (frames, channels); return the frames queued, fewer when the ring is full."""
        with self._lock:
            frames = min(len(data), self.capacity - self._fill)
            end = (self._start + self._fill) % self.capacity
            first = min(frames, self.capacity - end)
            self._data[end : end + first] = data[:first]
            self._data[: frames - first] = data[first:frames]
            self._fill += frames
            return frames

    def counts(self) -> RingCounts:
        """Return the ring's counts; ``ran_dry`` starts again."""
        with self._lock:
            ran_dry, self._ran_dry = self._ran_dry, False
            return RingCounts(self._fill, self._dropped, ran_dry)

    def reset(self) -> None:
        """Empty the ring: nothing of before plays, and the first short read is no dropout."""
        with self._lock:
            self._start = self._fill = 0
            self._played = self._ran_dry = False

    def joined(self) -> None:
        """The ring joined a mixer: its first short read is no dropout (what it holds stays)."""
        with self._lock:
            self._played = self._ran_dry = False

    def read_add(self, out: np.ndarray) -> None:
        """Add the next ``len(out)`` frames to ``out``; count what the ring lacked once it played."""
        with self._lock:
            frames = len(out)
            played = min(frames, self._fill)
            first = min(played, self.capacity - self._start)
            out[:first] += self._data[self._start : self._start + first]
            out[first:played] += self._data[: played - first]
            self._start = (self._start + played) % self.capacity
            self._fill -= played
            if played < frames and self._played:
                self._ran_dry = True
                self._dropped += frames - played
            if played:
                self._played = True


class PyMixer:
    """The rings a Python-side stream plays, summed at each period (``mix``).

    Args:
        channels: Interleaved channels of the stream and of every ring.
    """

    def __init__(self, channels: int) -> None:
        self.channels = channels
        self._rings: tuple[PyRing, ...] = ()
        self._lock = threading.Lock()
        self.delivered = 0
        """Frames the device asked for, since the mixer was made."""
        self.period_frames = 0
        """Frames of the last period the device asked for."""

    def ring(self, frames: int) -> PyRing:
        """Return a new ring of ``frames`` frames for this mixer's channels; it plays once ``add``-ed."""
        return PyRing(self.channels, frames)

    def add(self, ring: PyRing) -> None:
        """Sum ``ring`` from the next period on; its first short read is no dropout."""
        with self._lock:
            if ring not in self._rings:
                ring.joined()
                self._rings = (*self._rings, ring)

    def remove(self, ring: PyRing) -> None:
        """Stop summing ``ring``; an unknown ring is ignored."""
        with self._lock:
            self._rings = tuple(r for r in self._rings if r is not ring)

    def clear(self) -> None:
        """Stop summing every ring: the stream closed."""
        with self._lock:
            self._rings = ()

    def mix(self, frames: int) -> np.ndarray:
        """Return the next (``frames``, channels) float32: every ring's frames, summed."""
        out = np.zeros((frames, self.channels), dtype=np.float32)
        for ring in self._rings:
            ring.read_add(out)
        self.delivered += frames
        self.period_frames = frames
        return out
