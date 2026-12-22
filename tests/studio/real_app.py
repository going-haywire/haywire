"""The studio's app built for real, with every file watcher it starts stopped after.

``HaywireApp`` turns file watching on, as the studio must, so each library installed for
editing is watched, the ones in ``barn/`` among them, whatever the workspace. Left running, a
watcher reloads what tests in other workers write there and logs the failures into this
worker's error ledger (#530). A test that turns watching on stops its own watchers
(``.insights/project_tests_never_write_into_barn.md``).
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any


def watchdog_threads() -> set[threading.Thread]:
    """The live threads of watchdog: each watcher's observer and the emitters it runs."""
    return {thread for thread in threading.enumerate() if type(thread).__module__.startswith("watchdog.")}


@contextmanager
def haywire_app(workspace_root: Path) -> Iterator[Any]:
    """The studio's ``HaywireApp`` at ``workspace_root``; its watchers stopped, and checked, after."""
    from haywire_studio.app import HaywireApp

    before = watchdog_threads()
    app = HaywireApp(workspace_root=str(workspace_root))
    registry = app.library_service.get_library_registry()  # kept: a test may replace the service
    try:
        yield app
    finally:
        for name in registry.list_names():
            library = registry.get_library(name)
            if library is not None:
                library.file_watcher.stop()
    left = watchdog_threads() - before
    assert not left, f"{len(left)} watchdog threads left running"
