"""Fixtures of the file menus' tests: the panel folder's page, real session and tier.

``tests/ui/panel/conftest.py`` holds them: ``user`` (a page under NiceGUI's user simulation, its
pages deleted after the test), ``studio`` (a real session of the studio rooted at ``tmp_path``,
the project the Files editor lists) and ``tier`` (the tier every principal holds).
"""

from __future__ import annotations

from tests.ui.panel.conftest import anyio_backend, studio, tier, user  # noqa: F401
