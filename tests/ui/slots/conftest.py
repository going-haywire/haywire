"""Fixtures for the slot tests: the studio's real shell for a real session, and editors of the test's own.

``studio``, ``studio_user``, ``open_shell``, ``open_page`` and ``tier`` are the studio folder's own
(``tests/studio/conftest.py``), imported here as ``tests/ui/editors/conftest.py`` imports them;
``open_page`` opens the shell of a new session, which reads the layout the project last saved.
``editor_library`` is the UI folders' (``tests/ui/conftest.py``): it scans a library of the test's
own editors into the session library system's editor registry for one test (``on_slot.py``).
"""

from __future__ import annotations

from tests.studio.conftest import open_page, open_shell, studio, studio_user, tier  # noqa: F401
