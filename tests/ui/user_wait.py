"""Waiting in NiceGUI user-simulation tests, the counterpart of ``tests.ui.harness.nav.wait_until``.

Two waits, one for each kind of assertion, and each is read by an ``assert``:

- ``assert await eventually(check)``: something must happen;
- ``assert await quiet(check, for_s=0.5)``: something must not happen, watched for a time.

Neither raises: the ``assert`` in front of it does, with its message. ``tests/test_user_wait.py``
fails any ``await eventually(…)`` or ``await quiet(…)`` in ``tests/`` whose result is dropped: a
wait nobody reads can't fail (CS-V9).
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable


async def eventually(check: Callable[[], object], timeout_s: float = 5.0, interval_s: float = 0.01) -> bool:
    """Poll *check* until it returns something true, or *timeout_s* has passed; return whether it did.

    For a result that a ``ui.timer`` or an event handler delivers on the event loop: how
    long that takes varies with the machine, so a fixed sleep is either too short or wasted.
    Running out of time does not raise: the ``assert`` in front of the call does, with its
    message. The timeout only bounds a failing run, so a passing one never waits for it.

    Not for asserting that nothing happens: that is ``quiet``.

    Example::

        send(user, anchor, "mouseenter")
        assert await eventually(lambda: menu.value is True), "the anchor's menu opens on hover"
    """
    deadline = time.monotonic() + timeout_s
    while True:
        if check():
            return True
        if time.monotonic() >= deadline:
            return False
        await asyncio.sleep(interval_s)


async def quiet(happened: Callable[[], object], *, for_s: float, interval_s: float = 0.01) -> bool:
    """Watch *happened* for *for_s* seconds on the event loop; return whether it stayed false throughout.

    For asserting that something does not happen (a refused edit, a menu that must not open):
    there is no event to wait for, so the wait is a time, and the call names it. Check
    *happened* against the state you start from: if it is already true, ``quiet`` returns
    ``False`` at once. It returns ``False`` as soon as *happened* comes true, so a failing run
    does not wait out its time. A passing run always does: keep *for_s* short (0.5 s is the
    suite's), long enough for the handler that would act to have run.

    Example::

        browser_sends(user, EnterGroupEvent(node_id=node))
        assert await quiet(lambda: bool(asked), for_s=0.5), "below operate, nothing enters"
    """
    deadline = time.monotonic() + for_s
    while True:
        if happened():
            return False
        if time.monotonic() >= deadline:
            return True
        await asyncio.sleep(interval_s)
