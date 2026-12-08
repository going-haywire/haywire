"""Tests for build_event_handler_map — the standalone routing utility that scans
handler sources for @handles_event-decorated methods.

These tests exercise the mechanism that allows GraphCanvasManager to delegate
event dispatch to external handler objects instead of hosting every handler
method itself.
"""

from __future__ import annotations

import pytest

from haybale_graph_editor.editors.graph_canvas.event_handlers import build_event_handler_map, handles_event
from haywire.ui.components.graph.event_definitions import (
    SelectionChangedEvent,
    UserDragStartEvent,
)

pytestmark = pytest.mark.unit


# ---------------------------------------------------------------------------
# Scanning behaviour
# ---------------------------------------------------------------------------


def test_scans_multiple_sources():
    """Merges handlers from multiple independent sources."""

    class DragHandlers:
        @handles_event(UserDragStartEvent)
        def on_drag_start(self, event):
            pass

    class SelectionHandlers:
        @handles_event(SelectionChangedEvent)
        def on_selection(self, event):
            pass

    drag = DragHandlers()
    selection = SelectionHandlers()
    result = build_event_handler_map([drag, selection])

    assert "userDragStart" in result
    assert "selectionChanged" in result
    assert result["userDragStart"] == drag.on_drag_start
    assert result["selectionChanged"] == selection.on_selection


def test_later_source_wins_on_collision():
    """When two sources register the same event, the later source takes precedence."""

    class First:
        @handles_event(UserDragStartEvent)
        def handler_a(self, event):
            pass

    class Second:
        @handles_event(UserDragStartEvent)
        def handler_b(self, event):
            pass

    first, second = First(), Second()
    result = build_event_handler_map([first, second])

    assert result["userDragStart"] == second.handler_b
