"""Whether the program held the interpreter, and for how long: a thread that asks to sleep 5 ms.

A Python thread that sleeps 5 ms wakes late by as long as something else held the interpreter
(a collection, an import, UI work, a node that does not release it). Device Out asks it, after its
ring ran dry, whether the whole program was held or only its graph was slow (the audio soak's
``GilWatch`` in ``workbench/playground/audio-soak/soak.py``).
"""

from __future__ import annotations

import threading
import time
from collections import deque

#: Seconds the ticker asks to sleep. Only a hold longer than a buffer, 20 ms at least, drops out, so
#: 5 ms tells every such hold apart; 1 ms cost three times the CPU (0.9 % of a core against 0.3 %)
#: for nothing more (#446).
TICK_SECONDS = 0.005
#: Seconds a tick must wake late to count as a hold: less is the OS's own scheduling.
LEAST_HOLD_SECONDS = 0.003
#: Seconds the holds are kept, to be asked about after a dropout.
KEEP_SECONDS = 10.0
#: Seconds ``release`` waits for the ticker to end: one tick, unless the program holds the interpreter.
STOP_WAIT_SECONDS = 2.0


class HoldWatch:
    """A ticker thread that notes each time the interpreter was held, while anyone uses it.

    ``acquire`` and ``release`` count the users: the thread runs while there is one, so an app
    that plays nothing has no thread waking 200 times a second; the last ``release`` returns once
    the thread has ended. ``longest`` returns the longest hold that overlapped a time span, from
    the last ``KEEP_SECONDS``.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._users = 0
        self._stop: threading.Event | None = None
        self._thread: threading.Thread | None = None
        self._holds: deque[tuple[float, float]] = deque()
        """Each hold as (when the ticker woke, seconds it woke late), oldest first."""

    @property
    def running(self) -> bool:
        return self._stop is not None

    def acquire(self) -> None:
        """Count a user; the first starts the thread."""
        with self._lock:
            self._users += 1
            if self._stop is None:
                stop = threading.Event()
                self._stop = stop
                self._thread = threading.Thread(
                    target=self._run, args=(stop,), name="audio-hold-watch", daemon=True
                )
                self._thread.start()

    def release(self) -> None:
        """Count a user less; the last stops the thread and waits for it to end."""
        thread: threading.Thread | None = None
        with self._lock:
            self._users = max(0, self._users - 1)
            if self._users == 0 and self._stop is not None:
                self._stop.set()
                self._stop = None
                thread, self._thread = self._thread, None
        # Outside the lock: the ticker takes it to note a hold before it sees the stop.
        if thread is not None:
            thread.join(timeout=STOP_WAIT_SECONDS)

    def longest(self, since: float, until: float) -> float:
        """Return the seconds of the longest hold that overlapped ``since``..``until`` (monotonic), or 0."""
        with self._lock:
            holds = list(self._holds)
        return max((late for woke, late in holds if woke >= since and woke - late <= until), default=0.0)

    def note(self, woke: float, late: float) -> None:
        """Note that the ticker woke at ``woke`` (monotonic), ``late`` seconds late."""
        if late < LEAST_HOLD_SECONDS:
            return
        with self._lock:
            self._holds.append((woke, late))
            while self._holds and self._holds[0][0] < woke - KEEP_SECONDS:
                self._holds.popleft()

    def _run(self, stop: threading.Event) -> None:
        while not stop.is_set():
            asked = time.monotonic()
            time.sleep(TICK_SECONDS)
            woke = time.monotonic()
            self.note(woke, woke - asked - TICK_SECONDS)
