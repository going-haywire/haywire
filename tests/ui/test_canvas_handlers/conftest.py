"""Fixtures for the canvas handlers' tests on a real graph editor (``tests/graph_editor/real_editor.py``)."""

from __future__ import annotations

from collections.abc import AsyncGenerator, Iterator

import pytest
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from tests.graph_editor.real_editor import Studio, studio_session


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
    """NiceGUI's simulated user, for ``real_editor.open_graph_editor``."""
    async with user_simulation() as u:
        yield u
