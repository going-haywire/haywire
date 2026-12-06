"""What a Device In or Device Out shows about its audio: one state, and one hint when it drops out.

- ``Dropout``: a cause of dropouts and the one sentence that names what to change.
- ``DropoutWatch``: the worst cause seen within the hold time, from the node's counters; it logs
  each burst of dropouts when it starts and when it ends.
- ``input_dropouts`` and ``output_dropouts``: a node's counters by cause.
- ``silent_status``: the status of a node whose device went silent.
- ``counter_text``: a node's counters as its Counters setting holds them, ``lost=0 overflow=1``.

The counters stay on the device objects (``DeviceInput``, ``DeviceOutput``); the node shows the
state and the hint only.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass

from haybale_audio.io.device import DeviceInput, DeviceOutput
from haybale_audio.manager.health import DeviceHealth

logger = logging.getLogger(__name__)

#: Seconds a node shows *Dropouts* after its last dropout.
HOLD_S = 10.0
#: The state word of a node that dropped out within ``HOLD_S``.
DROPOUTS = "Dropouts"


@dataclass(frozen=True)
class Dropout:
    """A cause of dropouts: ``rank`` orders the causes, lowest first (what the user can act on).

    ``name`` is the cause's counter as the log and Farmhand name it.
    """

    rank: int
    name: str
    hint: str


#: Device In's queue overflowed: the flow fell behind the device.
GRAPH_BEHIND = Dropout(0, "lost", "Input dropouts: the graph can't keep up. Make it lighter.")
#: Device Out's queue ran dry, or Prefill cannot hold a device period.
GRAPH_LATE = Dropout(1, "stalls", "Dropouts: the graph delivers audio late. Raise Prefill.")
#: The output device ran dry while audio played.
DEVICE_DRY = Dropout(2, "late", "Dropouts: the device ran dry. Raise its Device Buffer in Audio devices.")
#: The device lost or skipped input while the program was busy.
BUSY = Dropout(3, "busy", "Input dropouts: Haywire was busy.")


class DropoutWatch:
    """Which cause a node shows now: the worst one that dropped out within ``hold_s``.

    ``look`` takes each cause's count so far; a count above the one of the last look is a new
    dropout. A count below it (the device was taken again, so its counts restarted) is no dropout.
    A burst of dropouts is logged as a warning (the audio is degraded, still running) when it starts
    and when the node is clean for ``hold_s`` again, with each cause's count since the node started.

    Args:
        hold_s: Seconds a cause is shown after its last dropout.
        clock: Returns the time in seconds.
        what: Returns the node and device the log names, such as ``Device Out 'Speakers'``.

    Example::

        watch = DropoutWatch()
        watch.look(output_dropouts(out))  # None while it plays clean
        watch.look(output_dropouts(out))  # DEVICE_DRY once ``late_writes`` grew, for 10 s
    """

    def __init__(
        self,
        hold_s: float = HOLD_S,
        clock: Callable[[], float] = time.monotonic,
        what: Callable[[], str] = lambda: "An audio node",
    ) -> None:
        self._hold_s = hold_s
        self._clock = clock
        self._what = what
        self._shown: Dropout | None = None
        self._counts: dict[Dropout, int] = {}
        self._seen: dict[Dropout, float] = {}
        """When each cause last dropped out."""

    def look(self, counts: Mapping[Dropout, int], now: Iterable[Dropout] = ()) -> Dropout | None:
        """Return the cause to show, or ``None`` while nothing dropped out within the hold time.

        Args:
            counts: Each cause's count since the node started.
            now: Causes that hold at this moment whatever the counts say (a Prefill too small).
        """
        at = self._clock()
        for cause, count in counts.items():
            if count > self._counts.get(cause, 0):
                self._seen[cause] = at
            self._counts[cause] = count
        for cause in now:
            self._seen[cause] = at
        held = [cause for cause, seen in self._seen.items() if at - seen < self._hold_s]
        shown = min(held, key=lambda cause: cause.rank) if held else None
        if (shown is None) != (self._shown is None):
            totals = ", ".join(f"{cause.name} {count}" for cause, count in self._counts.items())
            if shown is not None:
                logger.warning("%s: dropouts start. %s (%s)", self._what(), shown.hint, totals)
            else:
                logger.warning("%s: dropouts ended (%s since it started)", self._what(), totals)
        self._shown = shown
        return shown

    @property
    def shown(self) -> Dropout | None:
        """The cause the last ``look`` returned."""
        return self._shown

    def counts(self) -> dict[str, int]:
        """Return each cause's count at the last ``look``, by its name."""
        return {cause.name: count for cause, count in self._counts.items()}

    def reset(self) -> None:
        """Forget every count and dropout: the node stopped."""
        self._counts.clear()
        self._seen.clear()
        self._shown = None


def input_dropouts(device: DeviceInput) -> dict[Dropout, int]:
    """Return Device In's counts by cause: blocks lost, and the times the device lost or skipped input."""
    return {GRAPH_BEHIND: device.lost, BUSY: device.overflows + device.missed_frames}


def output_dropouts(out: DeviceOutput) -> dict[Dropout, int]:
    """Return Device Out's counts by cause: restarts after the queue ran dry, and the device running dry."""
    return {GRAPH_LATE: out.underruns, DEVICE_DRY: out.late_writes}


def silent_status(health: DeviceHealth | None) -> str | None:
    """Return the status of a node whose device is ``silent``; ``None`` for any other health."""
    if health is None or health.state != "silent":
        return None
    return "Reviving the device" if health.reviving else "Not working"


def rate_text(sample_rate: int) -> str:
    """Return a sample rate as the status shows it: ``48 kHz``, ``44.1 kHz``."""
    return f"{sample_rate / 1000:g} kHz"


def counter_text(counts: Mapping[str, int]) -> str:
    """Return ``counts`` as a node's Counters setting holds them: ``lost=0 overflow=1 missed_ms=12``.

    Names and counts hold no spaces, so splitting at spaces and then at ``=`` reads it back.
    """
    return " ".join(f"{name}={count}" for name, count in counts.items())
