"""Fixtures for the studio's tests on a real session (CS-V3).

The same as the haystack's (``tests/haystack/conftest.py``): a session of the studio over the
session library system, its states enabled in a container of the test's own, rooted at
``tmp_path``; the session's real ``HaystackState``; and NiceGUI's ``user`` fixture as the browser.
None of them is autouse: the docs generator's tests here run in a subprocess and need none.
"""

from __future__ import annotations

import dataclasses
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from typing import Any

import pytest

from tests.graph_editor.real_editor import Studio, studio_session
from tests.haystack.conftest import haystack, studio_user, tier  # noqa: F401
from tests.studio.real_shell import open_studio


@pytest.fixture
def studio(own_ambient_di, library_system, tmp_path) -> Iterator[Studio]:
    """A real session over the session library system, its states enabled, rooted at ``tmp_path``.

    The project folder holds a ``graphs/`` folder, as a new project does.
    """
    (tmp_path / "graphs").mkdir(exist_ok=True)
    yield from studio_session(library_system, tmp_path)


@pytest.fixture
async def open_shell(studio_user, studio) -> AsyncIterator[Callable[[], Awaitable[Any]]]:  # noqa: F811
    """Open the studio's shell for the session on a page (``real_shell.py``); cleaned up after the test.

    A call, not a value: a test sets up what the shell should find on its first draw, then opens it.
    Every shell the page drew is cleaned up with ``AppShell.cleanup``, as
    ``HaywireApp.on_client_deleted`` does for a closed window: a reload's too, which would
    otherwise stay subscribed to the session library system's registries (#601).
    """
    drawn: list[Any] = []

    async def open_() -> Any:
        return await open_studio(studio_user, studio, drawn)

    yield open_
    for shell in drawn:
        shell.cleanup()


@pytest.fixture
async def open_page(studio_user, studio) -> AsyncIterator[Callable[[], Awaitable[Any]]]:  # noqa: F811
    """Open the studio's shell on a new page, for a new session of the studio; cleaned up after the test.

    A new session reads the workspace layout the project last saved, as a window opened later
    does (``real_editor.Studio.new_session``). Every shell the page drew is cleaned up, as
    ``open_shell`` cleans up its own.
    """
    drawn: list[Any] = []

    async def open_() -> Any:
        return await open_studio(
            studio_user, dataclasses.replace(studio, session=studio.new_session()), drawn
        )

    yield open_
    for shell in drawn:
        shell.cleanup()
