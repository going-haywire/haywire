from __future__ import annotations

from collections.abc import AsyncGenerator, Iterator

import pytest
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from tests.core.test_macro.test_detach_placement import macro_folder  # noqa: F401
from tests.graph_editor.real_editor import Studio, discard_pages, studio_session
from tests.graph_editor.test_graph_editor_placement_levels import macros  # noqa: F401


@pytest.fixture(autouse=True)
def _own_ambient_di(own_ambient_di):
    """Run every test in this directory against the session library system."""


@pytest.fixture
def studio(library_system, tmp_path) -> Iterator[Studio]:
    """A real session over the session library system, its states enabled (``real_editor``)."""
    yield from studio_session(library_system, tmp_path)


@pytest.fixture
async def studio_user() -> AsyncGenerator[User, None]:
    """NiceGUI's simulated user, for ``real_editor.open_graph_editor``.

    Its pages are deleted after the test, as NiceGUI deletes a page its browser left (``discard_pages``).
    """
    async with user_simulation() as u:
        yield u
        discard_pages()
