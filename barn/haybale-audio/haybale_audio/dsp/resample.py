"""Streaming resampler, and the controllers that keep a FIFO's depth steady and a ring's latency low."""

from __future__ import annotations

import math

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


#: How fast the return's speed changes, as a fraction of the rate a second: the return eases in
#: and out, so its pitch moves by about 3.5 cents a second and never jumps.
GLIDE_EASE = 2e-3


class Glide:
    """The return of a grown buffer: a speed up to ``speed`` that eases in and out at ``GLIDE_EASE``.

    ``update`` takes how far the buffer stands above where its return ends, in seconds, and returns
    the speed for the next stretch of audio, as a fraction of the rate: it rises towards the speed
    the excess asks and slows as the excess runs out, so it stops there and the pitch never jumps.
    Device Out's ring returns with it (``LatencyController``), and so does an Audio Mixer input
    (``PullBuffer``).

    Args:
        speed: The return speed, in seconds of buffer a second; 0 none.
    """

    def __init__(self, speed: float = 0.0) -> None:
        self.speed = speed
        """The return speed; its owner may change it while it plays."""
        self._now = 0.0
        """The return's speed now, as a fraction of the rate: it eases towards what the excess asks."""

    def update(self, excess: float, seconds: float) -> float:
        """Return the speed for the next ``seconds`` of audio, given ``excess`` seconds above the end."""
        # The speed that stops at the end when it slows at GLIDE_EASE: v = sqrt(2 a d).
        wanted = min(self.speed, math.sqrt(2 * GLIDE_EASE * max(0.0, excess)))
        step = GLIDE_EASE * seconds
        if wanted > self._now:
            self._now = min(wanted, self._now + step)
        else:  # it slows at GLIDE_EASE on its way down; a fill read low does not stop it short
            self._now = max(wanted, self._now - 2 * step)
        return self._now

    def reset(self) -> None:
        self._now = 0.0


class LatencyController:
    """Turns an output ring's fill into the ``trim`` that holds it at its least latency, ``target``.

    A PI controller on the fill's distance from the target, in seconds, with a time constant of
    ``settle_s`` and a weak integral (overdamped): a fill that glided down lands on the target,
    undershooting it by less than half a millisecond, and the integral absorbs the drift between
    the producer's clock and the device's (500 ppm moves the fill by 5 ms at most). The PI's trim
    never exceeds ``max_trim``, 0.1 % (1 ms a second, which nobody hears), and the integral learns
    only while it is below that limit, so it does not wind up.

    **The return.** A fill more than ``band`` seconds above the target, a latency the load raised,
    glides down faster than the PI steers: at ``glide`` seconds a second (the return speed, 0.005
    for 5 ms a second). It eases in and out at ``GLIDE_EASE`` (``Glide``), so the playback speed
    changes smoothly, and it reaches ``band`` as it slows to the PI's own steer, which then lands
    on the target. A ``glide`` at or below ``max_trim`` adds nothing: the fill glides at ``max_trim``.

    Args:
        target: Frames the ring holds at its least latency.
        rate: The ring's frames a second.
        max_trim: The PI's largest steer, as a fraction of the rate.
        settle_s: The PI's time constant, in seconds.
        glide: The return speed, in seconds of latency a second.
        band: Seconds above the target where the return ends.
    """

    def __init__(
        self,
        target: int,
        rate: int,
        max_trim: float = 1e-3,
        settle_s: float = 20.0,
        glide: float = 0.0,
        band: float = 0.0,
    ) -> None:
        if rate <= 0 or settle_s <= 0:
            raise ValueError(f"rate and settle_s must be positive, got {rate} and {settle_s}")
        self.target = target
        """Frames the fill is held at; its owner may move it while it plays."""
        self.rate = rate
        self.max_trim = max_trim
        self._glide = Glide(glide)
        self.band = band
        """Seconds above the target where the return ends; its owner may move it while it plays."""
        self.kp = 2.0 / settle_s
        self.ki = self.kp**2 / 20
        self._integral = 0.0

    @property
    def glide(self) -> float:
        """The return speed; its owner may change it while it plays."""
        return self._glide.speed

    @glide.setter
    def glide(self, speed: float) -> None:
        self._glide.speed = speed

    def update(self, fill: int, seconds: float) -> float:
        """Return the trim for the next ``seconds`` of audio, given the frames the ring holds now."""
        error = (fill - self.target) / self.rate
        trim = self.kp * error + self.ki * self._integral
        if abs(trim) < self.max_trim:
            self._integral += error * seconds
        trim = max(-self.max_trim, min(self.max_trim, trim))
        speed = self._glide.update(error - self.band, seconds)
        return max(trim, speed) if speed > 0 else trim  # a slow producer steers below 0

    def seconds_to(self, excess: float) -> float:
        """Return the seconds the return takes from rest over ``excess`` seconds of fill above ``band``."""
        if excess <= 0:
            return 0.0
        speed = self.glide
        if speed <= self.max_trim:
            return excess / self.max_trim
        if excess >= speed * speed / GLIDE_EASE:  # it reaches the speed: eases in, glides, eases out
            return excess / speed + speed / GLIDE_EASE
        return 2 * math.sqrt(excess / GLIDE_EASE)

    def reset(self) -> None:
        self._integral = 0.0
        self._glide.reset()
