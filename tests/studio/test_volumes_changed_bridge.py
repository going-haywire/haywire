"""Every window of the studio hears ``VolumesChanged`` when the volume store changes, from any thread.

The Volumes editor writes the store from the event loop, and a library that ensures its volume
when it is enabled writes it from whatever thread enables it (``ensure_volume``). The studio's app
bridges the store to the signal when NiceGUI starts it (``HaywireApp._wire_store_broadcasts``,
an ``on_startup`` handler), hopping onto the loop first.

The app is the studio's own (``real_app.haywire_app``), started by NiceGUI's user simulation from a
main file, as ``haywire studio`` starts it (``test_app/studio_main.py``). The store is a real one
under ``tmp_path``; each window is a session of the app's own session manager.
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

from haywire.core.signals import VolumesChanged
from haywire.core.volumes import VolumeStore, ensure_volume, set_volume_store
from tests.conftest import _restore_ambient_di, _snapshot_ambient_di
from tests.studio.real_app import haywire_app
from tests.studio.test_app import studio_main

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


@pytest.fixture
def store(tmp_path: Path) -> Iterator[VolumeStore]:
    """The process's volume store, a real one under ``tmp_path``; put back after."""
    from haywire.core.volumes import get_volume_store

    previous = get_volume_store()
    fresh = VolumeStore(tmp_path / "volumes.toml")
    set_volume_store(fresh)
    yield fresh
    set_volume_store(previous)


@dataclass
class Window:
    """What a window heard: ``heard`` is set at ``VolumesChanged``, on the threads in ``threads``."""

    heard: asyncio.Event = field(default_factory=asyncio.Event)
    threads: list[int] = field(default_factory=list)

    def hear(self, _signal: object) -> None:
        self.threads.append(threading.get_ident())
        self.heard.set()


@pytest.fixture
async def windows(tmp_path: Path, store: VolumeStore) -> AsyncIterator[list[Window]]:
    """Two windows of a started studio, each recording when and where it hears ``VolumesChanged``."""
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
                session.subscribe(VolumesChanged, window.hear)
            yield opened
    finally:
        stack.close()
        sys.modules.update(kept)
        _restore_ambient_di(snapshot)


async def _all_heard(windows: list[Window]) -> None:
    await asyncio.wait_for(asyncio.gather(*(window.heard.wait() for window in windows)), timeout=10)


async def test_a_write_on_the_event_loop_reaches_every_window(windows, store, tmp_path) -> None:
    """As the Volumes editor adds a volume."""
    store.add("user:volume:scans", label="Scans", description="", location=tmp_path)

    await _all_heard(windows)


async def test_a_volume_ensured_from_another_thread_reaches_every_window(windows, tmp_path) -> None:
    """As a library enabled off the loop ensures its volume.

    Each window hears it on the event loop's thread: a window's handlers redraw its page, and
    NiceGUI's elements are not safe to change from another thread.
    """
    await asyncio.to_thread(
        ensure_volume, "haybale-testing:volume:probes", label="Probes", description="", location=tmp_path
    )

    await _all_heard(windows)
    assert [window.threads for window in windows] == [[threading.get_ident()]] * 2
