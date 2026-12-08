"""The Audio Devices editor's users of a Line: listening to an input, and the test tone on an output.

They are users like any node's, so the Line counts them, keeps them through its grace period and
sums the tone with whatever else plays. ``Listening.put`` runs on the Line's thread and does nothing.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

from haybale_audio.io.lines import LINE_BLOCK

if TYPE_CHECKING:
    from haybale_audio.io.lines import OutputLine
    from haybale_audio.io.meter import PeakMeter
    from haybale_audio.io.streams import OutputRing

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
    """A user of an output Line that plays the test tone once on every channel.

    ``play`` makes the tone for the Line's rate and channels, writes all of it into a ring of its
    own and has the Line play it; ``stop`` gives the ring back. At each of the Line's looks it
    notes in the Line's meter what of the tone played since the last.
    """

    def __init__(self) -> None:
        self._ring: OutputRing | None = None
        self._meter: PeakMeter | None = None
        self._tone = np.zeros((0, 1), dtype=np.float32)
        self._noted = 0

    def play(self, line: OutputLine) -> None:
        """Write the whole tone into a new ring of ``line`` and play it.

        Raises:
            LineClosed: The Line closed meanwhile.
        """
        tone = tone_frames(line.sample_rate, line.channels)
        ring = line.ring(len(tone) + LINE_BLOCK)
        ring.write(tone)
        self._tone, self._noted, self._meter = tone, 0, line.meter
        self._ring = ring
        line.play(ring)

    def stop(self, line: OutputLine) -> None:
        """Take the tone's ring out of ``line``; nothing more of it plays."""
        ring, self._ring = self._ring, None
        if ring is not None:
            line.drop(ring)

    @property
    def done(self) -> bool:
        """Whether the whole tone has been played."""
        ring = self._ring
        return ring is not None and ring.counts().fill == 0

    def look(self) -> int:
        """Note in the meter what of the tone played since the last look; it counts no dropouts.

        ``OutputUser``: runs on the Line's watch.
        """
        ring, meter = self._ring, self._meter
        if ring is not None and meter is not None:
            played = len(self._tone) - ring.counts().fill
            if played > self._noted:
                meter.note(self._tone[self._noted : played].T)
                self._noted = played
        return 0


def tone_frames(sample_rate: int, channels: int) -> np.ndarray:
    """Return the test tone at ``sample_rate`` as (frames, ``channels``) float32, faded in and out."""
    frames = max(1, round(TONE_S * sample_rate))
    t = np.arange(frames, dtype=np.float64) / sample_rate
    tone = 10 ** (TONE_DB / 20) * np.sin(2 * np.pi * TONE_HZ * t)
    fade = min(frames // 2, max(1, round(TONE_FADE_S * sample_rate)))
    ramp = np.linspace(0.0, 1.0, fade)
    tone[:fade] *= ramp
    tone[-fade:] *= ramp[::-1]
    column = tone.astype(np.float32)[:, None]
    return np.ascontiguousarray(np.broadcast_to(column, (frames, max(1, channels))))
