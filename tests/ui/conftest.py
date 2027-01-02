"""Fixtures the UI folders share: a page under NiceGUI's user simulation, a real session and its context.

``user`` (and ``studio_user``, the same page under the name the canvas tests use) opens a page;
its pages are deleted after the test, as NiceGUI deletes a page its browser left, so whatever the
page drew lets go of the bag or registry it subscribed to (``real_editor.discard_pages``).

``studio`` is a real session of the studio (``real_editor.studio_session``), and ``ctx`` its
context: a row's menu publishes on the session and resolves a component's source through the app.

A folder's own conftest may define a fixture of the same name, which its tests take instead:
``tests/ui/editors``, ``tests/ui/shell`` and ``tests/ui/slots`` take the studio folder's
``studio`` and ``studio_user`` (``tests/studio/conftest.py``), and ``tests/ui/widget`` a ``user``
that keeps its pages.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator, Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from haywire.core.access import AccessTier, access_provider, set_access_provider
from haywire.core.session.context import SessionContext
from tests.access_stubs import TierStub
from tests.graph_editor.real_editor import Studio, discard_pages, studio_session
from tests.ui.panel.on_panels import PanelLibrary, drop_panel_libraries, write_panel_library
from tests.ui.slots.on_slot import EditorLibrary, drop_editor_library, write_editor_library


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def user() -> AsyncGenerator[User, None]:
    """A simulated user, who opens the page a test draws on; the pages go with the test."""
    async with user_simulation() as u:
        yield u
        discard_pages()


@pytest.fixture
async def studio_user() -> AsyncGenerator[User, None]:
    """A simulated user, for ``real_editor.open_graph_editor``; the pages go with the test."""
    async with user_simulation() as u:
        yield u
        discard_pages()


@pytest.fixture
def studio(own_ambient_di: Any, library_system: Any, tmp_path: Any) -> Iterator[Studio]:
    """A real session over the session library system, its states enabled, rooted at ``tmp_path``.

    ``studio_session`` sets the ambient DI globals as the studio's startup does;
    ``own_ambient_di`` puts them back after the test.
    """
    yield from studio_session(library_system, tmp_path)


@pytest.fixture
def ctx(studio: Studio) -> SessionContext:
    """The context of the studio's session, as a panel of its Properties editor receives it."""
    return studio.session.context


@pytest.fixture
def tier() -> Iterator[Callable[[AccessTier], None]]:
    """Set the tier every principal holds for the rest of the test: ``tier(AccessTier.VIEW)``.

    The studio reads a principal's tier from its roster, a file under ``~/.haywire``; the stub
    answers in its place. The provider before the test is restored after it.
    """
    previous = access_provider()
    yield lambda held: set_access_provider(TierStub(lambda _name: held))
    set_access_provider(previous)


@pytest.fixture
def panel_library(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[..., PanelLibrary]]:
    """Write a library's panel modules under ``tmp_path`` and scan them: ``panel_library({stem: source})``.

    See ``on_panels.write_panel_library``; the modules it wrote are forgotten after the test.
    """
    written: list[PanelLibrary] = []

    def write(modules: dict[str, str], registry: Any = None) -> PanelLibrary:
        written.append(write_panel_library(tmp_path, monkeypatch, modules, registry))
        return written[-1]

    yield write
    drop_panel_libraries(*written)


@pytest.fixture
def editor_library(
    library_system: Any,
    tmp_path: Path,
    open_shell: Any,
) -> Iterator[Callable[[dict[str, str]], EditorLibrary]]:
    """Scan a library's editor modules into the session's editor registry (``on_slot.py``).

    ``editor_library({stem: source})``. It takes ``open_shell``, the studio folder's
    (``tests/studio/conftest.py``), which the folders that use it take from there.

    Called while a shell is open, the registry tells the shell's slots, as a library installed
    while the studio runs does. The editors are taken out after the test, as the library's
    disable takes them out, before the shell is cleaned up (it takes ``open_shell``), so the slots
    of a shell still open hear it.
    """
    from haywire.ui.editor.registry import EditorRegistry

    registry = library_system.injector.get(EditorRegistry)
    written: list[EditorLibrary] = []

    def write(modules: dict[str, str]) -> EditorLibrary:
        root = tmp_path / f"editors_{len(written)}"
        root.mkdir()
        written.append(write_editor_library(root, registry, modules))
        return written[-1]

    yield write
    for library in reversed(written):
        drop_editor_library(library)
