"""The studio's app built for real, with every file watcher it starts stopped after.

``HaywireApp`` turns file watching on, as the studio must, so each library installed for
editing is watched, the ones in ``barn/`` among them, whatever the workspace. Left running, a
watcher reloads what tests in other workers write there and logs the failures into this
worker's error ledger (#530). A test that turns watching on stops its own watchers
(``.insights/project_tests_never_write_into_barn.md``).
"""

from __future__ import annotations

import sys
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest


def watchdog_threads() -> set[threading.Thread]:
    """The live threads of watchdog: each watcher's observer and the emitters it runs."""
    return {thread for thread in threading.enumerate() if type(thread).__module__.startswith("watchdog.")}


def _stop_watchers(registry: Any) -> None:
    for name in registry.list_names():
        library = registry.get_library(name)
        if library is not None:
            library.file_watcher.stop()


@contextmanager
def haywire_app(workspace_root: Path) -> Iterator[Any]:
    """The studio's ``HaywireApp`` at ``workspace_root``; its watchers stopped, and checked, after.

    The app sets the ambient DI context as the studio's startup does, its workspace root among
    it; the previous context is put back after, or a later test of the worker would see this
    app's project open (#410; tests/README.md, *Ambient DI in tests*).
    """
    from haywire_studio.app import HaywireApp
    from tests.conftest import _restore_ambient_di, _snapshot_ambient_di

    before = watchdog_threads()
    snap = _snapshot_ambient_di()
    try:
        app = HaywireApp(workspace_root=str(workspace_root))
        registry = app.library_service.get_library_registry()  # kept: a test may replace the service
        try:
            yield app
        finally:
            _stop_watchers(registry)
    finally:
        _restore_ambient_di(snap)
    left = watchdog_threads() - before
    assert not left, f"{len(left)} watchdog threads left running"


@contextmanager
def watchers_stopped() -> Iterator[None]:
    """Stop, after the block, the watchers of a ``HaywireApp`` the code under test built itself, and check.

    For a test that starts the studio as its command does (``run_app`` builds the app): the app's
    library system is the ambient one once it is built.
    """
    from haywire.core.di.config import get_library_system

    before = watchdog_threads()
    try:
        yield
    finally:
        _stop_watchers(get_library_system().get_library_registry())
    left = watchdog_threads() - before
    assert not left, f"{len(left)} watchdog threads left running"


@contextmanager
def serving(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[dict[str, Any]]]:
    """NiceGUI's app as the studio leaves it to serve, no server started; yield what each start asked for.

    ``ui.run`` starts uvicorn on a port and opens a browser: the network and the OS, the edge of the
    process. Here it records the arguments of each call (``host``, ``port``, ``show``, ...) instead.
    Everything the studio adds to NiceGUI's app before it (routes, middleware, lifecycle handlers)
    stays on the app for the block, so a request through it is a real ASGI call; NiceGUI's own reset
    takes them off again at either end. The reset drops from ``sys.modules`` the module of each page
    outside ``tests.``, the studio's among them; they are put back after
    (``.insights/project_user_simulation_drops_page_modules.md``).
    """
    from nicegui import ui
    from nicegui.testing.general import nicegui_reset_globals

    starts: list[dict[str, Any]] = []
    # A copy first: another thread may import while this loops (.insights/project_sys_modules_copy.md).
    kept = {
        name: module for name, module in list(sys.modules.items()) if name.split(".")[0] == "haywire_studio"
    }
    monkeypatch.setattr(ui, "run", lambda *_args, **kwargs: starts.append(kwargs))
    try:
        with nicegui_reset_globals():
            yield starts
    finally:
        sys.modules.update(kept)
