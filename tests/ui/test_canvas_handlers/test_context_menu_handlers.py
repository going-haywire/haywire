"""Tests for IContextMenuProvider protocol and ContextMenuHandlers.

ContextMenuHandlers translates canvas events into intent calls on an
IContextMenuProvider. The provider decides how to surface the menu
(currently PopupContextMenu; future: session-context-driven panels).
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from haybale_graph_editor.editors.graph_canvas.handlers.context_menu import (
    ContextMenuHandlers,
    IContextMenuProvider,
)
from haywire.ui.components.graph.event_definitions import (
    ContextMenuEdgeEvent,
)

pytestmark = pytest.mark.unit


# ---------------------------------------------------------------------------
# Spy provider — records intent calls
# ---------------------------------------------------------------------------


class SpyProvider(IContextMenuProvider):
    def __init__(self):
        self.canvas_calls = []
        self.edge_calls = []
        self.selection_calls = []

    def on_canvas_context(self, pos, canvas_pos, pending_connection=None):
        self.canvas_calls.append((pos, canvas_pos))

    def on_edge_context(self, pos, edge_id, edge, state, at_sink_end=False, canvas_pos=None):
        self.edge_calls.append((pos, edge_id, edge, state))

    def on_selection_context(self, pos, nodes, edges):
        self.selection_calls.append((pos, nodes, edges))


@pytest.fixture
def provider():
    return SpyProvider()


@pytest.fixture
def visual_layer():
    vl = MagicMock()
    # default: edge not in the graph
    vl.graph.get_edge_wrapper.return_value = None
    return vl


@pytest.fixture
def handler(visual_layer, provider):
    return ContextMenuHandlers(visual_layer=visual_layer, provider=provider)


# ---------------------------------------------------------------------------
# Canvas context menu
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Edge context menu
# ---------------------------------------------------------------------------


def test_edge_event_calls_on_edge_context_when_found(handler, provider, visual_layer):
    """When the edge is found, on_edge_context is called with edge + state."""
    mock_wrapper = MagicMock()
    mock_wrapper.edge = "fake-edge-obj"
    mock_wrapper.get_state.return_value = "fake-state"
    visual_layer.graph.get_edge_wrapper.return_value = mock_wrapper

    handler.process_context_menu(
        ContextMenuEdgeEvent(screenX=1, screenY=2, canvasX=10, canvasY=20, edge_id="e1")
    )
    assert len(provider.edge_calls) == 1
    pos, edge_id, edge, state = provider.edge_calls[0]
    assert edge_id == "e1"
    assert edge == "fake-edge-obj"
    assert state == "fake-state"


# ---------------------------------------------------------------------------
# Selection context menu
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Protocol structure
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Handler registration
# ---------------------------------------------------------------------------
