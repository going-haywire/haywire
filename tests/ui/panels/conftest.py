"""Fixtures for the graph editor's panel tests on a real page and session: the panel folder's own.

``tests/ui/panel/conftest.py`` holds them (``user``, ``studio``); they are imported here, as
``tests/ui/graph_canvas/conftest.py`` imports the canvas handlers' fixtures.
"""

from __future__ import annotations

from tests.ui.panel.conftest import anyio_backend, studio, user  # noqa: F401
