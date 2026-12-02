"""The Audio Devices editor's users of a Line: listening to an input, and the test tone on an output.

They are users like any node's, so the Line counts them, keeps them through its grace period and
sums the tone with whatever else plays. ``Listening.put`` and ``ToneUser.pull`` run on the Line's
threads and only slice what was made before.
"""

from __future__ import annotations

import numpy as np

#: The test tone's pitch, in Hz.
TONE_HZ = 440.0
#: The test tone's level, in dBFS: quiet, well below a normal program's peaks.
TONE_DB = -20.0
#: The test tone's length, in seconds.
TONE_S = 1.0
#: The test tone's fade in and out, in seconds, so it starts and ends without a click.
TONE_FADE_S = 0.01


class Listening:
    """A user of an input Line that only keeps it open, so the meters show a device no graph uses.

    It discards every block; listening never records anything.
    """

    def put(self, data: np.ndarray) -> None:
        """Discard ``data``; the Line's meter has already seen it."""


class ToneUser:
    """A user of an output Line that plays the test tone once on every channel, then nothing.

    It plays silence until ``prepare`` made the tone for the Line's rate and channels, which the
    taker calls once the Line is open, so the Line's thread only slices it.
    """

    def __init__(self) -> None:
        self._tone: np.ndarray | None = None
        self._at = 0

    def prepare(self, sample_rate: int, channels: int) -> None:
        """Make the tone for a Line of ``sample_rate`` and ``channels``; it plays from now on."""
        frames = max(1, round(TONE_S * sample_rate))
        t = np.arange(frames, dtype=np.float64) / sample_rate
        tone = 10 ** (TONE_DB / 20) * np.sin(2 * np.pi * TONE_HZ * t)
        fade = min(frames // 2, max(1, round(TONE_FADE_S * sample_rate)))
        ramp = np.linspace(0.0, 1.0, fade)
        tone[:fade] *= ramp
        tone[-fade:] *= ramp[::-1]
        self._tone = np.ascontiguousarray(
            np.broadcast_to(tone.astype(np.float32), (max(1, channels), frames))
        )

    @property
    def done(self) -> bool:
        """Whether the whole tone has been played."""
        tone = self._tone
        return tone is not None and self._at >= tone.shape[1]

    def pull(self, frames: int) -> np.ndarray | None:
        """The tone's next ``frames`` (channels, frames), the last ones padded with silence.

        ``None`` before ``prepare`` and after the tone.
        """
        tone = self._tone
        if tone is None:
            return None
        start = self._at
        total = tone.shape[1]
        if start >= total:
            return None
        self._at = start + frames
        if start + frames <= total:
            return tone[:, start : start + frames]
        tail = np.zeros((tone.shape[0], frames), dtype=np.float32)
        tail[:, : total - start] = tone[:, start:]
        return tail

    def late(self, frames: int) -> bool:
        """Never late: the tone is all there."""
        return False

    @property
    def playing(self) -> bool:
        """Whether the tone plays now."""
        return self._tone is not None and not self.done
