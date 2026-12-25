"""Fixtures for the menu tests on a real page and session: the panel folder's own.

``tests/ui/panel/conftest.py`` holds them (``user``, ``studio``, ``ctx``, ``tier``,
``panel_library``); they are imported here, as ``tests/ui/panels/conftest.py`` imports them.
"""

from __future__ import annotations

from tests.ui.panel.conftest import anyio_backend, ctx, panel_library, studio, tier, user  # noqa: F401
