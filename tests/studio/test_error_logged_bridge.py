"""Every window of the studio hears ``ErrorLogged`` when the error ledger records an error, from any thread.

``ErrorLogged`` is a cross-session signal: a new error is a fact of the process, so every session's
Errors editor and unseen badge refresh (docs/guides/signals.md, the framework vocabulary). The ledger
knows nothing of signals or sessions; it records from the event loop and from the watchdog and scan
threads, and fires a listener. The studio's app bridges that listener to the signal when NiceGUI
starts it (``HaywireApp._wire_store_broadcasts``, an ``on_startup`` handler), hopping onto the loop
first (docs/architecture/errors/errors-arch.md).

The app is the studio's own (``real_app.haywire_app``), started by NiceGUI's user simulation from a
main file, as ``haywire studio`` starts it (``test_app/studio_main.py``). The ledger is a real one of
the test's own; an error reaches it through ``report_failure``, the helper every error boundary
records with. Each window is a session of the app's own session manager.
"""

from __future__ import annotations

import asyncio
import sys
import threading
from collections.abc import AsyncIterator, Iterator
from contextlib import ExitStack
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from nicegui.testing.user_simulation import user_simulation

from haywire.core.errors.boundary import report_failure
from haywire.core.errors.ledger import ErrorLedger, get_error_ledger, set_error_ledger
from haywire.core.signals import ErrorLogged
from tests.conftest import _restore_ambient_di, _snapshot_ambient_di
from tests.studio.real_app import haywire_app
from tests.studio.test_app import studio_main

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


@pytest.fixture
def ledger() -> Iterator[ErrorLedger]:
    """The process's error ledger, a fresh one; put back after."""
    previous = get_error_ledger()
    fresh = ErrorLedger()
    set_error_ledger(fresh)
    yield fresh
    set_error_ledger(previous)


@dataclass
class Window:
    """What a window heard: ``heard`` is set at ``ErrorLogged``, on the threads in ``threads``."""

    heard: asyncio.Event = field(default_factory=asyncio.Event)
    threads: list[int] = field(default_factory=list)

    def hear(self, _signal: object) -> None:
        self.threads.append(threading.get_ident())
        self.heard.set()


@pytest.fixture
async def windows(tmp_path: Path, ledger: ErrorLedger) -> AsyncIterator[list[Window]]:
    """Two windows of a started studio, each recording when and where it hears ``ErrorLogged``."""
    stack = ExitStack()
    built: list[Any] = []
    snapshot = _snapshot_ambient_di()
    # A copy first: another thread may import while this loops (.insights/project_sys_modules_copy.md).
    kept = {
        name: module for name, module in list(sys.modules.items()) if name.split(".")[0] == "haywire_studio"
    }
    workspace = tmp_path / "workspace"
    workspace.mkdir()

    def build() -> None:
        built.append(stack.enter_context(haywire_app(workspace)))

    try:
        async with user_simulation(main_file=studio_main.main_file(build)):
            (app,) = built
            opened = [Window(), Window()]
            for window in opened:
                session = app.session_manager.create_session(
                    app_state=app, workspace_manager=app.workspace_manager
                )
                session.subscribe(ErrorLogged, window.hear)
            yield opened
    finally:
        stack.close()
        sys.modules.update(kept)
        _restore_ambient_di(snapshot)


def _record_an_error() -> None:
    """Record a new error as a boundary does: a caught exception, reported."""
    try:
        raise RuntimeError("probe")
    except RuntimeError as exc:
        logged = report_failure(exc, operation="Hot reload")
    assert logged is not None
    assert not logged.ledger_merged


async def _all_heard(windows: list[Window]) -> None:
    await asyncio.wait_for(asyncio.gather(*(window.heard.wait() for window in windows)), timeout=10)


async def test_an_error_recorded_on_the_event_loop_reaches_every_window(windows) -> None:
    """As a signal handler or an undo that fails records its error."""
    assert not any(window.heard.is_set() for window in windows)

    _record_an_error()

    await _all_heard(windows)


async def test_an_error_recorded_on_another_thread_reaches_every_window(windows) -> None:
    """As a hot reload that fails in the file watcher's thread records its error.

    Each window hears it on the event loop's thread: a window's handlers redraw its page, and
    NiceGUI's elements are not safe to change from another thread.
    """
    assert not any(window.heard.is_set() for window in windows)

    await asyncio.to_thread(_record_an_error)

    await _all_heard(windows)
    assert [window.threads for window in windows] == [[threading.get_ident()]] * 2
