"""Fixtures for the canvas handlers' tests on a real graph editor (``tests/graph_editor/real_editor.py``)."""

from __future__ import annotations

from collections.abc import AsyncGenerator, Iterator
from typing import Any

import pytest
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from haywire.core.access import access_provider, set_access_provider
from tests.access_stubs import TierStub
from tests.graph_editor.real_editor import Studio, discard_pages, studio_session
from tests.graph_editor.test_graph_editor_placement_levels import macros  # noqa: F401


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def studio(own_ambient_di, library_system, tmp_path) -> Iterator[Studio]:
    """A real session over the session library system, its states enabled (``real_editor``).

    ``studio_session`` sets the ambient DI globals as the studio's startup does;
    ``own_ambient_di`` puts them back after the test.
    """
    yield from studio_session(library_system, tmp_path)


@pytest.fixture
async def studio_user() -> AsyncGenerator[User, None]:
    """NiceGUI's simulated user, for ``real_editor.open_graph_editor``.

    Its pages are deleted after the test, as NiceGUI deletes a page its browser left (``discard_pages``).
    """
    async with user_simulation() as u:
        yield u
        discard_pages()


@pytest.fixture
def tier() -> Iterator[Any]:
    """Set the principal's tier for the rest of the test: ``tier(AccessTier.EDIT)``; restored after."""
    previous = access_provider()
    yield lambda t: set_access_provider(TierStub(lambda _name: t))
    set_access_provider(previous)
