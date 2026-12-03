"""PeakMeter: each channel's peak since a reader last looked, kept on the audio thread without allocating.

A Line calls ``PeakMeter.note`` with every block it records or plays. Readers (the Audio Devices
editor's meters) each open a ``PeakTap`` and ``take`` the peaks since their last look. While no tap
is open ``note`` returns at once, so a Line nobody meters pays nothing.

The audio thread only folds the block into each tap's preallocated arrays; it never takes a lock or
calls into the rest of the program. A tap's reader flips between two arrays, so a peak noted while
the reader looks lands in the next look, or, rarely, is lost to it: the meters are for the eye.
"""

from __future__ import annotations

import math
import threading

import numpy as np

#: The quietest level the meters show, in dBFS; anything below reads 0.
FLOOR_DB = -60.0
#: The byte a clipping channel reads (a peak at or above full scale).
CLIP_BYTE = 255
#: The byte full scale (0 dBFS) reads just below clipping.
FULL_BYTE = 254
#: A peak at or above this is clipping.
CLIP_LEVEL = 0.999


class PeakTap:
    """One reader's peaks of a ``PeakMeter``: the largest absolute sample per channel since ``take``."""

    def __init__(self, channels: int) -> None:
        self.channels = channels
        self._peaks = (np.zeros(channels, dtype=np.float32), np.zeros(channels, dtype=np.float32))
        self._index = 0
        """The array the audio thread folds into now."""

    def fold(self, peak: np.ndarray) -> None:
        """Fold a block's per-channel absolute peak in; the audio thread's. ``peak`` has ``channels``."""
        peaks = self._peaks[self._index]
        np.maximum(peaks, peak, out=peaks)

    def take(self) -> np.ndarray:
        """Return each channel's peak since the last ``take`` (a new array), and start again."""
        index = self._index
        self._index = 1 - index
        peaks = self._peaks[index]
        taken = peaks.copy()
        peaks.fill(0.0)
        return taken


class PeakMeter:
    """Each channel's peak of the blocks a Line records or plays, for every open ``PeakTap``.

    Args:
        channels: The Line's channels.
    """

    def __init__(self, channels: int) -> None:
        self.channels = max(1, channels)
        self._taps: tuple[PeakTap, ...] = ()
        self._lock = threading.Lock()
        """Held while a tap opens or closes; never by the audio thread."""
        self._high = np.zeros(self.channels, dtype=np.float32)
        self._low = np.zeros(self.channels, dtype=np.float32)
        self._peak = np.zeros(self.channels, dtype=np.float32)

    @property
    def tapped(self) -> bool:
        """Whether a reader looks at the meter now."""
        return bool(self._taps)

    def open_tap(self) -> PeakTap:
        """Open a reader's tap; close it with ``close_tap`` once it no longer looks."""
        tap = PeakTap(self.channels)
        with self._lock:
            self._taps = (*self._taps, tap)
        return tap

    def close_tap(self, tap: PeakTap) -> None:
        """Stop folding blocks into ``tap``; an unknown tap is ignored."""
        with self._lock:
            self._taps = tuple(t for t in self._taps if t is not tap)

    def note(self, block: np.ndarray) -> None:
        """Fold ``block`` (``channels``, frames) float32 into every open tap; on the audio thread.

        Allocates nothing: the block's per-channel extremes go into preallocated arrays. A block of
        another channel count is not the Line's, and is ignored.
        """
        taps = self._taps
        if not taps or block.ndim != 2 or block.shape[0] != self.channels or block.shape[1] == 0:
            return
        high, low, peak = self._high, self._low, self._peak
        np.max(block, axis=1, out=high)
        np.min(block, axis=1, out=low)
        np.negative(low, out=low)
        np.maximum(high, low, out=peak)
        for tap in taps:
            tap.fold(peak)


def clipping(peak: float) -> bool:
    """Whether ``peak`` clips: at or above full scale, or not a number (a graph's broken signal)."""
    return peak >= CLIP_LEVEL or math.isnan(peak)


def level_byte(peak: float) -> int:
    """The byte a meter frame carries for ``peak``: 0 below ``FLOOR_DB``, to 254 at 0 dBFS, 255 clipping.

    A NaN clips: a signal that is not a number shows on the clip mark, never stops the meters.
    """
    if clipping(peak):
        return CLIP_BYTE
    if peak <= 0.0:
        return 0
    db = 20.0 * math.log10(peak)
    if db <= FLOOR_DB:
        return 0
    return max(1, min(FULL_BYTE, round((db - FLOOR_DB) / -FLOOR_DB * FULL_BYTE)))


def level_db(peak: float) -> float:
    """``peak`` in dBFS, ``-inf`` for silence."""
    return 20.0 * math.log10(peak) if peak > 0.0 else -math.inf
