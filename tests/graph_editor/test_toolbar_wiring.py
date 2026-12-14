"""The selection toolbar's panel tree declares no ``redraw_on``.

The toolbar is event-driven (ADR-0029, *Redraw*): it is drawn when the canvas reports the
selection's bounds and subscribes to nothing, so a ``redraw_on`` on any panel it reaches would
never fire, silently. The tree it reaches runs through the overflow panel's ``hosts=`` into the
whole selection menu. The test reads the studio's own panel registry, every library's panels
registered, so a panel any library hangs on that tree is in the walk.

That the toolbar's events reach it (``selectionBounds``, ``selectionBoundsHide``) is
``test_selection_toolbar_provider.py``'s, through a real editor.
"""

from __future__ import annotations

import pytest

from haybale_graph_editor.surfaces import SelectionMenu, SelectionToolbar

pytestmark = pytest.mark.integration


def test_no_panel_the_selection_toolbar_reaches_declares_a_redraw(library_system):
    registry = library_system.get_panel_registry()
    assert registry.get_panels(SelectionToolbar), "the toolbar's panels are registered"
    assert registry.get_panels(SelectionMenu), "and the menu its overflow hosts"

    assert registry.get_redraw_signals(SelectionToolbar) == set()
