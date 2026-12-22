"""The studio's app holds the container its libraries' states live in."""

from __future__ import annotations

from haywire.core.state import LibraryStateContainer
from tests.studio.real_app import haywire_app


def test_app_exposes_library_state_container(tmp_path):
    with haywire_app(tmp_path) as app:
        assert isinstance(app.library_state_container, LibraryStateContainer)
