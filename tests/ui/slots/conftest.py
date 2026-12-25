"""Fixtures for the slot tests: the studio's real shell for a real session, and editors of the test's own.

``studio``, ``studio_user``, ``open_shell`` and ``tier`` are the studio folder's own
(``tests/studio/conftest.py``), imported here as ``tests/ui/menus/conftest.py`` imports the panel
folder's. ``open_page`` opens the shell of a new session, which reads the layout the project last
saved. ``editor_library`` scans a library of the test's own editors into the session library
system's editor registry for one test (``on_slot.py``).
"""

from __future__ import annotations

import dataclasses
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.studio.conftest import open_shell, studio, studio_user, tier  # noqa: F401
from tests.studio.real_shell import open_studio
from tests.ui.slots.on_slot import EditorLibrary, drop_editor_library, write_editor_library


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def editor_library(
    library_system: Any,
    tmp_path: Path,
    open_shell: Any,  # noqa: F811
) -> Iterator[Callable[[dict[str, str]], EditorLibrary]]:
    """Scan a library's editor modules into the session's editor registry.

    ``editor_library({stem: source})``.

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


@pytest.fixture
async def open_page(studio_user: Any, studio: Any) -> AsyncIterator[Callable[[], Awaitable[Any]]]:  # noqa: F811
    """Open the studio's shell on a new page, for a new session of the studio; cleaned up after the test.

    A new session reads the workspace layout the project last saved, as a window opened later
    does (``real_editor.Studio.new_session``). The shell is drawn as ``open_shell`` draws it.
    """
    opened: list[Any] = []

    async def open_() -> Any:
        shell = await open_studio(studio_user, dataclasses.replace(studio, session=studio.new_session()))
        opened.append(shell)
        return shell

    yield open_
    for shell in opened:
        shell.cleanup()
