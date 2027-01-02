"""Fixtures for the editor tests: the studio's real shell for a real session, and editors of the test's own.

``studio``, ``studio_user``, ``open_shell`` and ``tier`` are the studio folder's own
(``tests/studio/conftest.py``), imported here as ``tests/ui/slots/conftest.py`` imports them;
``editor_library`` is the UI folders' (``tests/ui/conftest.py``).
"""

from __future__ import annotations

from tests.studio.conftest import open_shell, studio, studio_user, tier  # noqa: F401
