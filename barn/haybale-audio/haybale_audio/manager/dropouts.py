"""What a Device In or Device Out shows about its audio: one state, and one hint when it drops out.

- ``Dropout``: a cause of dropouts and the one sentence that names what to change.
- ``DropoutWatch``: the worst cause that dropped out again within the hold time, from the node's
  counters; it logs a single dropout, and each burst of dropouts when it starts and when it ends.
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

#: Seconds a node shows *Dropouts* after its last dropout; a cause shows once it drops out twice within it.
HOLD_S = 10.0
#: Looks with a new dropout of one cause, within ``HOLD_S``, before the node shows it.
REPEATS = 2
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
#: Device Out's ring stalled: the flow stopped delivering.
GRAPH_LATE = Dropout(1, "stalls", "Dropouts: the graph stops delivering audio.")
#: Device Out's ring ran dry while it played: the device played silence.
DEVICE_DRY = Dropout(
    2, "late", "Dropouts: the device ran dry. Raise its Minimum latency in Audio devices to start higher."
)
#: The device lost or skipped input while the program was busy.
BUSY = Dropout(3, "busy", "Input dropouts: Haywire was busy.")


class DropoutWatch:
    """Which cause a node shows now: the worst one that keeps dropping out.

    ``look`` takes each cause's count so far; a count above the one of the last look is a new
    dropout. A count below it (the device was taken again, so its counts restarted) is no dropout.
    A cause shows once it dropped out in ``REPEATS`` looks within ``hold_s``, and until it is clean
    for ``hold_s``: a single dropout, such as one short input gap a minute, is counted and logged
    but not shown. Logged as warnings (the audio is degraded, still running): a single dropout, and
    a burst when it starts and when it ends, with each cause's count since the node started.

    Args:
        hold_s: Seconds a cause is shown after its last dropout.
        clock: Returns the time in seconds.
        what: Returns the node and device the log names, such as ``Device Out 'Speakers'``.
        detail: Returns the numbers behind the dropouts (the last hold, the buffer's growth), which
            a warning adds after the cause's hint; empty when there are none.

    Example::

        watch = DropoutWatch()
        watch.look(output_dropouts(out))  # None while it plays clean
        watch.look(output_dropouts(out))  # None after one late write: logged, not shown
        watch.look(output_dropouts(out))  # DEVICE_DRY once it grew again within 10 s
    """

    def __init__(
        self,
        hold_s: float = HOLD_S,
        clock: Callable[[], float] = time.monotonic,
        what: Callable[[], str] = lambda: "An audio node",
        detail: Callable[[], str] = lambda: "",
    ) -> None:
        self._hold_s = hold_s
        self._clock = clock
        self._what = what
        self._detail = detail
        self._shown: Dropout | None = None
        self._counts: dict[Dropout, int] = {}
        self._seen: dict[Dropout, list[float]] = {}
        """When each cause dropped out, the looks within ``hold_s``."""
        self._held: dict[Dropout, float] = {}
        """When each cause last held: dropped out again, or held at once (``now``)."""

    def look(self, counts: Mapping[Dropout, int], now: Iterable[Dropout] = ()) -> Dropout | None:
        """Return the cause to show, or ``None`` while nothing dropped out within the hold time.

        Args:
            counts: Each cause's count since the node started.
            now: Causes that hold at this moment whatever the counts say (a finding of the node itself).
        """
        at = self._clock()
        single: Dropout | None = None
        for cause, count in counts.items():
            if count > self._counts.get(cause, 0):
                seen = [when for when in self._seen.get(cause, []) if at - when < self._hold_s]
                self._seen[cause] = [*seen, at]
                if len(seen) + 1 >= REPEATS or cause in self._held:
                    self._held[cause] = at
                elif single is None or cause.rank < single.rank:
                    single = cause
            self._counts[cause] = count
        for cause in now:
            self._held[cause] = at
        held = [cause for cause, when in self._held.items() if at - when < self._hold_s]
        for cause in [cause for cause in self._held if cause not in held]:
            del self._held[cause]
        shown = min(held, key=lambda cause: cause.rank) if held else None
        totals = ", ".join(f"{cause.name} {count}" for cause, count in self._counts.items())
        if (shown is None) != (self._shown is None):
            if shown is not None:
                what, numbers = self._what(), self._numbers()
                logger.warning("%s: dropouts start. %s (%s)%s", what, shown.hint, totals, numbers)
            else:
                logger.warning("%s: dropouts ended (%s since it started)", self._what(), totals)
        elif shown is None and single is not None:
            what, numbers = self._what(), self._numbers()
            name = single.name
            logger.warning("%s: a single dropout (%s), not shown (%s).%s", what, name, totals, numbers)
        self._shown = shown
        return shown

    def _numbers(self) -> str:
        detail = self._detail()
        return f" {detail}" if detail else ""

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
        self._held.clear()
        self._shown = None


def input_dropouts(device: DeviceInput) -> dict[Dropout, int]:
    """Return Device In's counts by cause: blocks lost, and the times the device lost or skipped input."""
    return {GRAPH_BEHIND: device.lost, BUSY: device.overflows + device.missed_frames}


def output_dropouts(out: DeviceOutput) -> dict[Dropout, int]:
    """Return Device Out's counts by cause: its ring's stalls, and the looks that found it had run dry."""
    return {GRAPH_LATE: out.stalls, DEVICE_DRY: out.late}


def silent_status(health: DeviceHealth | None) -> str | None:
    """Return the status of a node whose device is ``silent``; ``None`` for any other health."""
    if health is None or health.state != "silent":
        return None
    return "Reviving the device" if health.reviving else "Not working"


def rate_text(sample_rate: int) -> str:
    """Return a sample rate as the status shows it: ``48 kHz``, ``44.1 kHz``."""
    return f"{sample_rate / 1000:g} kHz"


def counter_text(counts: Mapping[str, int | str]) -> str:
    """Return ``counts`` as a node's Counters setting holds them: ``lost=0 overflow=1 missed_ms=12``.

    Names and counts hold no spaces, so splitting at spaces and then at ``=`` reads it back.
    """
    return " ".join(f"{name}={count}" for name, count in counts.items())
