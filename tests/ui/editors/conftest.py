"""Fixtures for the editor tests: the studio's real shell for a real session, and editors of the test's own.

``studio``, ``studio_user``, ``open_shell`` and ``tier`` are the studio folder's own
(``tests/studio/conftest.py``), and ``editor_library`` the slot folder's (``tests/ui/slots/conftest.py``),
imported here as ``tests/ui/menus/conftest.py`` imports the panel folder's.
"""

from __future__ import annotations

from tests.studio.conftest import open_shell, studio, studio_user, tier  # noqa: F401
from tests.ui.slots.conftest import anyio_backend, editor_library  # noqa: F401
