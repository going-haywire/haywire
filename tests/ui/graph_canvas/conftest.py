"""Fixtures for the card and menu tests on a real graph editor: the canvas handlers' own.

``tests/ui/test_canvas_handlers/conftest.py`` holds them; they are imported here, as
``tests/graph_editor/conftest.py`` imports the macro fixtures.
"""

from __future__ import annotations

from tests.graph_editor.test_graph_editor_placement_levels import macros  # noqa: F401
from tests.ui.test_canvas_handlers.conftest import anyio_backend, studio, studio_user, tier  # noqa: F401
