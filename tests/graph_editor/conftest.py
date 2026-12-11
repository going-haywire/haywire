from __future__ import annotations

from collections.abc import AsyncGenerator, Iterator
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from tests.graph_editor.real_editor import Studio, studio_session


@pytest.fixture
def make_ctx_with_selection():
    """Return a factory that builds a minimal SessionContext stub with selection state.

    Uses the same SimpleNamespace pattern as test_selection_panels_unified.py so
    the stub satisfies ctx.data[EditState] lookups without a real DI container.
    """

    def _make(nodes, edges):
        edit = SimpleNamespace(selected_nodes=set(nodes), selected_edges=set(edges), active_node=None)
        data = MagicMock()
        data.__getitem__.return_value = edit
        return SimpleNamespace(data=data)

    return _make


from tests.core.test_macro.test_detach_placement import macro_folder  # noqa: E402, F401
from tests.graph_editor.test_graph_editor_placement_levels import macros  # noqa: E402, F401


@pytest.fixture(autouse=True)
def _own_ambient_di(own_ambient_di):
    """Run every test in this directory against the session library system."""


@pytest.fixture
def studio(library_system, tmp_path) -> Iterator[Studio]:
    """A real session over the session library system, its states enabled (``real_editor``)."""
    yield from studio_session(library_system, tmp_path)


@pytest.fixture
async def studio_user() -> AsyncGenerator[User, None]:
    """NiceGUI's simulated user, for ``real_editor.open_graph_editor``."""
    async with user_simulation() as u:
        yield u
