"""A jitter buffer that turns blocks of any rate and size into frames at a fixed rate."""

from __future__ import annotations

import numpy as np

from haybale_audio.dsp.channels import fit
from haybale_audio.dsp.fifo import FrameFifo
from haybale_audio.dsp.resample import DriftController, StreamResampler
from haybale_audio.value import AudioBlock

#: Frames over which playback fades in when it starts, and the last sample decays to silence when
#: the queue runs dry: a jump from silence to the signal, or back, is a click.
FADE_FRAMES = 128


class PullBuffer:
    """Queues blocks written by a producer and hands out frames to a consumer that pulls at its own pace.

    Blocks are converted to ``sample_rate`` and fitted to ``channels``. The drift controller adjusts
    the conversion ratio to hold the queue at ``prefill_blocks`` blocks of ``block_frames`` frames, so
    the producer's and the consumer's clocks may differ slightly. ``read`` returns ``None`` until the
    prefill is queued, and again after the queue runs dry. Playback starts at the prefill depth: audio
    queued beyond it is dropped. It fades in over ``FADE_FRAMES`` when it starts; when the queue runs
    dry, the last sample played decays to silence over as many frames, whether the queue ran dry
    within a read or at its end. Neither clicks.

    ``write`` and ``read`` may run on different threads.
    """

    def __init__(self, sample_rate: int, channels: int, block_frames: int, prefill_blocks: int = 4) -> None:
        if prefill_blocks <= 0 or block_frames <= 0:
            raise ValueError(
                f"prefill_blocks and block_frames must be positive, got {prefill_blocks} and {block_frames}"
            )
        self.sample_rate = sample_rate
        self.channels = channels
        self.target = block_frames * prefill_blocks
        self.restarts = 0  # times the queue ran dry
        # Room for the device's own buffer to fill while the prefill is queued.
        self._fifo = FrameFifo(channels, max(self.target * 4, sample_rate))
        self._resampler = StreamResampler(sample_rate)
        self._drift = DriftController(self.target)
        self._playing = False
        self._last = np.zeros(channels, dtype=np.float32)
        """The last frame read: where the decay starts when the queue runs dry at a read's start."""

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

    def ready(self, frames: int) -> bool:
        """Return whether ``read(frames)`` would return ``frames`` frames of queued audio."""
        needed = frames if self._playing else max(frames, self.target)
        return self._fifo.depth >= needed

    def write(self, block: AudioBlock) -> None:
        trim = self._drift.update(self._fifo.depth) if self._playing else 0.0
        converted = self._resampler.process(block, trim)
        if converted is not None:
            self._fifo.push(fit(converted.data, self.channels))

    def read(self, frames: int) -> np.ndarray | None:
        """Return (channels, ``frames``) float32, or ``None`` while the prefill is not queued.

        A read that finds fewer frames than asked is padded with silence and playback waits for the
        prefill again.
        """
        starting = not self._playing
        if starting:
            if self._fifo.depth < self.target:
                return None
            # Playback starts from the target depth: audio queued beyond it would only be drained
            # by the drift controller, slowly and with an overshoot.
            self._fifo.keep_newest(self.target)
            self._drift.reset()
            self._playing = True
        before = self._fifo.underruns
        out = self._fifo.pop(frames)
        if starting:
            fade = min(FADE_FRAMES, frames)
            out[:, :fade] *= np.linspace(0.0, 1.0, fade, dtype=np.float32)
        missing = self._fifo.underruns - before
        if missing:
            self.restarts += 1
            self._playing = False
            played = frames - missing
            start = out[:, played - 1] if played else self._last
            fade = min(FADE_FRAMES, missing)
            decay = np.linspace(1.0, 0.0, fade + 1, dtype=np.float32)[1:]
            out[:, played : played + fade] = start[:, None] * decay
        self._last = out[:, -1].copy()
        return out
