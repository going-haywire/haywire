"""Tests for InteractionHandlers — handles drag and edge-click events.

InteractionHandlers is a stateless handler object that translates canvas drag
events into Editor calls (which handle undo internally).
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from haybale_graph_editor.editors.graph_canvas.handlers.interaction import InteractionHandlers
from haywire.core.node.layout import PATCH, LayoutChannel
from haywire.ui.components.graph.event_definitions import (
    UserDragUpdateEvent,
)
from tests.conftest import edit_route

pytestmark = pytest.mark.unit

SWAPPED = LayoutChannel(
    "swapped", x="posY", y="posX", width="height", height="width", size_adapt="size_adapt", z="z"
)


@pytest.fixture
def editor():
    return MagicMock()


@pytest.fixture
def handler(editor):
    return InteractionHandlers(route=edit_route(editor))


# ---------------------------------------------------------------------------
# Drag start
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Drag update
# ---------------------------------------------------------------------------


def test_drag_update_calls_move_nodes_to(handler, editor):
    """DragUpdate forwards absolute positions to editor.move_nodes_to."""
    positions = {"n1": {"x": 100.0, "y": 80.0}, "n2": {"x": 200.0, "y": 160.0}}
    handler.process_drag_update(UserDragUpdateEvent(positions=positions))
    editor.move_nodes_to.assert_called_once_with(positions, PATCH)


# ---------------------------------------------------------------------------
# Drag end
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Handler registration
# ---------------------------------------------------------------------------


def test_drag_update_moves_through_the_canvas_channel(editor):
    positions = {"n1": {"x": 100.0, "y": 80.0}}
    InteractionHandlers(route=edit_route(editor), channel=SWAPPED).process_drag_update(
        UserDragUpdateEvent(positions=positions)
    )
    editor.move_nodes_to.assert_called_once_with(positions, SWAPPED)
