"""A jitter buffer that turns blocks of any rate and size into frames at a fixed rate."""

from __future__ import annotations

import numpy as np

from haybale_audio.dsp.channels import fit
from haybale_audio.dsp.fifo import FrameFifo
from haybale_audio.dsp.resample import DriftController, StreamResampler
from haybale_audio.value import AudioBlock

FADE_SECONDS = 0.005
"""Length of the fade-in at each playback start and of the ramp to silence where the queue runs dry."""


def fade_in_gains(start: int, frames: int, length: int) -> np.ndarray:
    """Gains 0 to 1 of a raised-cosine fade of ``length`` frames, for ``frames`` frames from ``start``."""
    position = np.arange(start + 1, start + frames + 1, dtype=np.float32)
    return (0.5 - 0.5 * np.cos(np.pi * np.minimum(position / length, 1.0))).astype(np.float32)


class PullBuffer:
    """Queues blocks written by a producer and hands out frames to a consumer that pulls at its own pace.

    Blocks are converted to ``sample_rate`` and fitted to ``channels``. The drift controller adjusts
    the conversion ratio to hold the queue at ``prefill_blocks`` blocks of ``block_frames`` frames, so
    the producer's and the consumer's clocks may differ slightly. ``read`` returns ``None`` until the
    prefill is queued, and again after the queue runs dry. Playback starts at the prefill depth: audio
    queued beyond it is dropped.

    Neither edge steps: each playback start fades in over ``FADE_SECONDS``, and where the queue runs
    dry the last frame played ramps to silence over the same time, so a source that starts or stops
    mid-waveform does not click.

    With ``max_ahead`` given, a burst that puts the queue more than ``max_ahead`` frames above the
    target while it plays (a producer that was held, then caught up at once) drops the oldest frames
    down to the target and counts them in ``trimmed``: the consumer skips, rather than playing late
    from then on.

    ``write`` and ``read`` may run on different threads.
    """

    def __init__(
        self,
        sample_rate: int,
        channels: int,
        block_frames: int,
        prefill_blocks: int = 4,
        max_ahead: int | None = None,
    ) -> None:
        if prefill_blocks <= 0 or block_frames <= 0:
            raise ValueError(
                f"prefill_blocks and block_frames must be positive, got {prefill_blocks} and {block_frames}"
            )
        self.sample_rate = sample_rate
        self.channels = channels
        self.target = block_frames * prefill_blocks
        self.restarts = 0  # times the queue ran dry
        self.trimmed = 0
        """Frames dropped because the queue ran more than ``max_ahead`` above the target."""
        self._max_ahead = max_ahead
        # Room for the device's own buffer to fill while the prefill is queued.
        self._fifo = FrameFifo(channels, max(self.target * 4, sample_rate))
        self._resampler = StreamResampler(sample_rate)
        self._drift = DriftController(self.target)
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
        """Frames dropped because the queue was full (``trimmed`` counts a burst's)."""
        return self._fifo.overruns

    @property
    def playing(self) -> bool:
        return self._playing

    def ready(self, frames: int) -> bool:
        """Return whether ``read(frames)`` would return ``frames`` frames of queued audio."""
        needed = frames if self._playing else max(frames, self.target)
        return self._fifo.depth >= needed

    def write(self, block: AudioBlock) -> None:
        trim = self._drift.update(self._fifo.depth) if self._playing else 0.0
        converted = self._resampler.process(block, trim)
        if converted is not None:
            self._fifo.push(fit(converted.data, self.channels))
        if self._playing and self._max_ahead is not None:
            excess = self._fifo.depth - self.target
            if excess > self._max_ahead:
                self._fifo.keep_newest(self.target)
                self.trimmed += excess

    def read(self, frames: int) -> np.ndarray | None:
        """Return (channels, ``frames``) float32, or ``None`` while the prefill is not queued.

        A read that finds fewer frames than asked ends with the ramp to silence, and playback waits for
        the prefill again. While it waits, reads return the rest of the ramp, then ``None``.
        """
        if not self._playing:
            if self._fifo.depth < self.target:
                ramp = self._tail(frames)
                self._last = ramp[:, -1:].copy() if ramp is not None else np.zeros_like(self._last)
                return ramp
            # Playback starts from the target depth: audio queued beyond it would only be drained
            # by the drift controller, slowly and with an overshoot.
            self._fifo.keep_newest(self.target)
            self._drift.reset()
            self._playing = True
            self._fade_in_at = 0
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
            self.restarts += 1
            self._playing = False
            # The new ramp takes over from the last frame played, a running ramp included.
            self._tail_from = out[:, filled - 1 : filled].copy() if filled else self._last
            self._tail_at = 0
            out[:, filled:] = self._tail(frames - filled)
        self._last = out[:, -1:].copy()
        return out

    def _tail(self, frames: int) -> np.ndarray | None:
        """The next ``frames`` of the ramp to silence, ``None`` when none runs."""
        if self._tail_at >= self._fade:
            return None
        gains = 1.0 - fade_in_gains(self._tail_at, frames, self._fade)
        self._tail_at = min(self._fade, self._tail_at + frames)
        return self._tail_from * gains
