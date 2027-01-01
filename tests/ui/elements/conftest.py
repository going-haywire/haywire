"""Fixtures of these tests: the panel folder's page under NiceGUI's user simulation.

``tests/ui/panel/conftest.py`` holds them: ``user`` (a page under NiceGUI's user simulation, its
pages deleted after the test, as NiceGUI deletes a page its browser left) and ``anyio_backend``.
"""

from __future__ import annotations

from tests.ui.panel.conftest import anyio_backend, user  # noqa: F401
