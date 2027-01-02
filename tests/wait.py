"""Waiting on another thread's state in plain tests, the counterpart of ``tests.ui.user_wait.eventually``."""

from __future__ import annotations

import sys
import time
from collections.abc import Callable

import pytest

#: Marks a test that needs a real thread to see a state within a window of the wall clock (a
#: watch that must look before the state changes again), which no clock the test moves on can
#: stand in for. It runs on Linux alone: macOS runners in demand wake a sleep tens of milliseconds
#: late (CI slept 94 ms for 30), and a CI run is not failed for the runner's load. Prefer a clock
#: the test controls (``tests/README.md``, *Time the code reads, the test controls*).
linux_only = pytest.mark.skipif(sys.platform != "linux", reason="a real thread's timing: Linux runners only")


def wait_until(check: Callable[[], object], timeout_s: float = 10.0, interval_s: float = 0.005) -> bool:
    """Poll *check* until it returns something true, or *timeout_s* has passed; return whether it did.

    For a result a worker thread, a timer or a server delivers: how long that takes varies
    with the machine's load, so a fixed sleep is either too short or wasted. The timeout only
    bounds a failing run, so make it generous. Running out of time does not raise: the
    ``assert`` in front of the call does, with its message, or the code branches on the
    result. ``tests/test_user_wait.py`` fails a call whose result is dropped (CS-V9).

    Not for asserting that nothing happens: there a fixed sleep is the only choice.

    Example::

        runner.start()
        assert wait_until(lambda: len(ran) == 3), ran
        assert ran == ["a", "b", "c"]
    """
    deadline = time.monotonic() + timeout_s
    while True:
        if check():
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(interval_s)
