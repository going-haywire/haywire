"""Streaming resampler, and the controllers that keep a FIFO's depth steady and a ring's latency low."""

from __future__ import annotations

import numpy as np
import samplerate

from haybale_audio.value import AudioBlock


class StreamResampler:
    """Converts blocks to ``target_rate``, keeping filter state across blocks so joins are seamless.

    ``trim`` nudges the ratio by that fraction on top of the nominal one: a positive trim makes
    fewer output frames per input frame. A drift controller sets it from block to block.
    """

    def __init__(self, target_rate: int, converter: str = "sinc_fastest") -> None:
        if target_rate <= 0:
            raise ValueError(f"target_rate must be positive, got {target_rate}")
        self.target_rate = target_rate
        self._converter = converter
        self._resampler: samplerate.Resampler | None = None
        self._format = (0, 0)

    def process(self, block: AudioBlock, trim: float = 0.0) -> AudioBlock | None:
        """Return ``block`` at the target rate, or ``None`` when the converter has no output yet.

        A change of channel count or sample rate starts a new conversion.
        """
        fmt = (block.channels, block.sample_rate)
        if self._resampler is None or fmt != self._format:
            self._resampler = samplerate.Resampler(self._converter, channels=block.channels)
            self._format = fmt
        ratio = self.target_rate / block.sample_rate * (1.0 - trim)
        out = self._resampler.process(np.ascontiguousarray(block.data.T), ratio)
        if len(out) == 0:
            return None
        return AudioBlock(np.ascontiguousarray(out.T, dtype=np.float32), self.target_rate)

    def reset(self) -> None:
        self._resampler = None


class DriftController:
    """PI controller: turns a FIFO's depth into the ``trim`` that holds it at ``target_depth``.

    A depth above the target gives a positive trim (fewer frames out). Against a constant clock
    offset the trim settles within 3% of it, after a few minutes, and at 48 kHz the depth swings
    about ±130 frames (3 ms) around the target with the default gains.

    The depth error counts at most as one ``target_depth`` and the trim never exceeds ``max_trim``,
    so a queue far off target is steered back gently and the controller does not overshoot when it
    gets there.
    """

    def __init__(
        self, target_depth: int, kp: float = 5e-4, ki: float = 1e-6, max_trim: float = 1e-3
    ) -> None:
        if target_depth <= 0:
            raise ValueError(f"target_depth must be positive, got {target_depth}")
        self.target_depth = target_depth
        self.kp = kp
        self.ki = ki
        self.max_trim = max_trim
        self._integral = 0.0

    def update(self, depth: int) -> float:
        """Return the trim for the next block, given the FIFO's current depth in frames."""
        error = max(-1.0, min(1.0, (depth - self.target_depth) / self.target_depth))
        limit = self.max_trim / self.ki
        self._integral = max(-limit, min(limit, self._integral + error))
        return max(-self.max_trim, min(self.max_trim, self.kp * error + self.ki * self._integral))

    def reset(self) -> None:
        self._integral = 0.0


class LatencyController:
    """Turns an output ring's fill into the ``trim`` that holds it at its least latency, ``target``.

    A PI controller on the fill's distance from the target, in seconds, with a time constant of
    ``settle_s`` and a weak integral (overdamped): a fill that glided down lands on the target,
    undershooting it by less than half a millisecond, and the integral absorbs the drift between
    the producer's clock and the device's (500 ppm moves the fill by 5 ms at most). The trim never
    exceeds ``max_trim``, 0.1 % by default (1 ms a second, which nobody hears): a fill far above
    the target, a latency the load raised, glides down at that rate, and the integral waits
    meanwhile (it learns only while the trim is not at its limit), so it does not wind up.

    Args:
        target: Frames the ring holds at its least latency.
        rate: The ring's frames a second.
        margin: Frames above ``target`` the fill may stand with the device's periods before the
            latency counts as raised (``raised``).
        max_trim: The largest steer, as a fraction of the rate.
        settle_s: The controller's time constant, in seconds.
    """

    def __init__(
        self, target: int, rate: int, margin: int, max_trim: float = 1e-3, settle_s: float = 20.0
    ) -> None:
        if rate <= 0 or margin < 0 or settle_s <= 0:
            raise ValueError(
                f"rate and settle_s must be positive, margin not negative: {rate}, {settle_s}, {margin}"
            )
        self.target = target
        self.rate = rate
        self.margin = margin
        self.max_trim = max_trim
        self.kp = 2.0 / settle_s
        self.ki = self.kp**2 / 20
        self._integral = 0.0

    def update(self, fill: int, seconds: float) -> float:
        """Return the trim for the next ``seconds`` of audio, given the frames the ring holds now."""
        error = (fill - self.target) / self.rate
        trim = self.kp * error + self.ki * self._integral
        if abs(trim) < self.max_trim:
            self._integral += error * seconds
        return max(-self.max_trim, min(self.max_trim, trim))

    def raised(self, fill: int) -> bool:
        """Whether ``fill`` is a latency the load raised: more than ``margin`` above the target."""
        return fill > self.target + self.margin

    def seconds_back(self, fill: int) -> float:
        """Seconds the glide takes ``fill`` back down to the target, about."""
        return max(0, fill - self.target) / self.rate / self.max_trim

    def reset(self) -> None:
        self._integral = 0.0
