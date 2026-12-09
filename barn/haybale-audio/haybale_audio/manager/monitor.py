"""Monitoring a device in the Audio Devices editor: its meters, numbers, listening and the test tone.

- ``SideTap``: one reader's peaks of a device's side, following its Line as it opens and closes.
- ``side_numbers``: the side's rate, period, latency, dropouts and missed input, read from its Line.
- ``SideTrouble``: whether a side dropped out or missed input lately, so ``Diagnostics.WARNINGS``
  shows its numbers.
- ``RowLevel``: the collapsed row's bar, its loudest channel held for a while, in a few steps.

Everything here runs on the event loop (the editor's timer, the meters' route). Listening and the
test tone are users of a Line (``haybale_audio.io.monitor_users``).
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass

import numpy as np

from haybale_audio.io.devices import Kind
from haybale_audio.io.lines import InputLine, Line, OutputLine
from haybale_audio.io.meter import PeakTap, clipping, level_db
from haybale_audio.manager.dropouts import HOLD_S as DROPOUT_HOLD_S
from haybale_audio.states.devices_state import AudioDevicesState

#: Seconds the collapsed bar holds the loudest level, and a clip or a dropout colours it.
HOLD_S = 2.0
#: The collapsed bar's steps above silence, by the level (dBFS) each starts at.
ROW_STEPS_DB = (-60.0, -30.0, -10.0)


class SideTap:
    """One reader's peaks of the ``kind`` side of the device ``name``, through whichever Line is open.

    ``take`` looks up the side's Line each time: a tap follows a Line that closed and a new one that
    opened (a replug, a revive, System default moving). ``close`` once the reader is done.
    """

    def __init__(self, state: AudioDevicesState, name: str, kind: Kind) -> None:
        self.state = state
        self.name = name
        self.kind = kind
        self._line: Line | None = None
        self._tap: PeakTap | None = None

    def line(self) -> Line | None:
        """The side's Line, open and not paused; ``None`` while it neither plays nor records."""
        line = self.state.line_of(self.name, self.kind)
        return line if line is not None and not line.paused else None

    def take(self) -> np.ndarray | None:
        """Each channel's peak since the last ``take``; ``None`` while the side has no running Line."""
        line = self.line()
        if line is not self._line:
            self._release()
            if line is not None:
                self._line, self._tap = line, line.meter.open_tap()
                return None  # the first look starts the count
        return self._tap.take() if self._tap is not None else None

    def close(self) -> None:
        """Stop reading: the Line's audio thread folds no more blocks for this tap."""
        self._release()

    def _release(self) -> None:
        if self._line is not None and self._tap is not None:
            self._line.meter.close_tap(self._tap)
        self._line, self._tap = None, None


@dataclass(frozen=True)
class SideNumbers:
    """What a running side reports: its rate, period, latency, dropouts and the input it missed."""

    sample_rate: int
    period_frames: int
    latency_ms: float
    dropouts: int
    channels: int
    missed_ms: float = 0.0
    """Input the device never delivered; always 0 for an output."""

    def text(self, full: bool = True) -> str:
        """The fold-out's line: ``48 kHz · 2 ch · period 256 · latency 10 ms · 0 dropouts``.

        An input that missed input ends with ``· missed 120 ms``. Not ``full``: the rate and the
        channels alone, ``48 kHz · 2 ch``.
        """
        rate = f"{self.sample_rate / 1000:g} kHz"
        if not full:
            return f"{rate} · {self.channels} ch"
        period = f"period {self.period_frames}" if self.period_frames else "period —"
        dropouts = f"{self.dropouts} dropout{'' if self.dropouts == 1 else 's'}"
        missed = f" · missed {self.missed_ms:.0f} ms" if self.missed_ms else ""
        return (
            f"{rate} · {self.channels} ch · {period} · latency {self.latency_ms:.0f} ms · {dropouts}{missed}"
        )


def side_numbers(line: Line) -> SideNumbers:
    """Read ``line``'s numbers; plain attribute reads, safe from the event loop."""
    if isinstance(line, OutputLine):
        rate = line.sample_rate or 1
        return SideNumbers(
            line.sample_rate,
            line.period_frames,
            1000 * line.device_latency,
            line.dropouts,
            line.channels,
        )
    assert isinstance(line, InputLine)
    rate = line.sample_rate or 1
    return SideNumbers(
        line.sample_rate,
        line.block_frames,
        1000 * line.latency,
        line.overflows + line.gaps,
        line.channels,
        1000 * line.missed_frames / rate,
    )


class SideTrouble:
    """Whether each side dropped out or missed input lately: ``Diagnostics.WARNINGS`` shows its numbers then.

    ``look`` takes a side's numbers at each of the editor's looks. A count above the one of the
    last look is trouble, for ``hold_s`` after it, as long as a node shows ``Dropouts``; a count
    below it (the Line opened again) is not, nor are the counts of the first look.

    Args:
        hold_s: Seconds a side counts as in trouble after its last dropout.
        clock: Returns the time in seconds.
    """

    def __init__(self, hold_s: float = DROPOUT_HOLD_S, clock: Callable[[], float] = time.monotonic) -> None:
        self._hold_s = hold_s
        self._clock = clock
        self._counts: dict[object, tuple[int, float]] = {}
        self._at: dict[object, float] = {}
        """When each side's counts last grew."""

    def look(self, side: object, numbers: SideNumbers) -> bool:
        """Note the numbers of ``side`` (any key); return whether it dropped out within ``hold_s``."""
        now = self._clock()
        counts = (numbers.dropouts, numbers.missed_ms)
        last = self._counts.get(side)
        self._counts[side] = counts
        if last is not None and (counts[0] > last[0] or counts[1] > last[1]):
            self._at[side] = now
        at = self._at.get(side)
        return at is not None and now - at < self._hold_s


def row_step(peak_db: float) -> int:
    """The collapsed bar's step for a level: 0 below the first of ``ROW_STEPS_DB``, up to its length."""
    return sum(1 for start in ROW_STEPS_DB if peak_db >= start)


class RowLevel:
    """The collapsed row's bar: its loudest channel's peak held for ``HOLD_S``, and its severity.

    ``update`` takes the peaks of one look and each running Line's dropout count, and returns the
    bar's step and whether a clip or a new dropout happened within ``HOLD_S``. The hold keeps the
    bar still through the gaps of speech, so it changes, and costs the browser a message, seldom.
    """

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._held: list[tuple[float, float]] = []
        """(when, level dBFS) of each look within ``HOLD_S``."""
        self._trouble_at = -1e9
        self._dropouts: dict[object, int] = {}
        """Each running Line's dropouts at the last look; a Line paused or closed is forgotten."""

    def update(self, peaks: np.ndarray | None, dropouts: Mapping[object, int]) -> tuple[int, bool]:
        """Take one look's ``peaks`` (``None``: nothing running) and ``dropouts``; return (step, trouble).

        ``dropouts`` holds each running Line's count, keyed by the Line: a count is compared with
        the same Line's last one only, so a Line that starts or resumes is no new dropout.
        """
        now = self._clock()
        if peaks is not None and len(peaks):
            loudest = float(np.max(peaks))
            if clipping(loudest):
                self._trouble_at = now
                loudest = 1.0
            self._held.append((now, level_db(loudest)))
        if any(count > self._dropouts.get(line, count) for line, count in dropouts.items()):
            self._trouble_at = now
        self._dropouts = dict(dropouts)
        self._held = [(at, db) for at, db in self._held if now - at < HOLD_S]
        step = row_step(max((db for _, db in self._held), default=-np.inf))
        return step, now - self._trouble_at < HOLD_S
