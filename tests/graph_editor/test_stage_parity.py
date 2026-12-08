"""Stage view edits like patch view: canvas events, menus, toolbar polls and the stage rows."""

from __future__ import annotations

import functools
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from haybale_graph_editor.access import level_mode
from haybale_graph_editor.editors.graph_canvas.event_handlers import build_event_handler_map
from haybale_graph_editor.editors.graph_canvas.graph_canvas_manager import GraphCanvasManager
from haybale_graph_editor.editors.graph_canvas.handlers.context_menu import (
    ContextMenuHandlers,
)
from haybale_graph_editor.editors.graph_canvas.handlers.interaction import InteractionHandlers
from haybale_graph_editor.editors.graph_canvas.handlers.selection import SelectionHandlers
from haybale_graph_editor.editors.graph_canvas.handlers.selection_toolbar import (
    SelectionToolbarHandlers,
)
from haybale_graph_editor.editors.graph_canvas.handlers.visual_layer import VisualLayerHandlers
from haybale_graph_editor.panels.graph.menu.selection.stage import (
    AddToStageMenuPanel,
    RemoveFromStageMenuPanel,
)
from haybale_graph_editor.states.edit_state import EditState
from haybale_graph_editor.surfaces import SelectionMenu
from haywire.core.access import AccessTier
from haywire.core.graph.edit_route import EditRoute
from haywire.core.graph.editor import Editor
from haywire.core.node.layout import PATCH, STAGE
from haywire.ui.components.graph.event_definitions import (
    AddToStageEvent,
    EdgeCreatedEvent,
    NodeCreateRequestEvent,
    RemoveFromStageEvent,
    SelectionChangedEvent,
    SyncEdgeReconnectEvent,
    UserDragEndEvent,
    UserDragStartEvent,
    UserDragUpdateEvent,
    UserPasteClipboardEvent,
    UserRemoveEvent,
    UserResizeEndEvent,
)
from tests.conftest import edit_route

pytestmark = pytest.mark.unit


# ---------------------------------------------------------------------------
# Dispatch on a stage canvas
# ---------------------------------------------------------------------------

_SOURCES = (
    VisualLayerHandlers,
    SelectionHandlers,
    InteractionHandlers,
    ContextMenuHandlers,
    SelectionToolbarHandlers,
)


def _recording_map(calls: list[str]) -> dict[str, Callable]:
    """The real handler map, each handler replaced by one that records its event type."""
    sources = [object.__new__(cls) for cls in _SOURCES]
    real = build_event_handler_map(sources)
    recorded: dict[str, Callable] = {}
    for event_type, handler in real.items():

        def record(event, _t=event_type):
            calls.append(_t)

        # Keeps the _handles_event_* markers the dispatcher reads.
        recorded[event_type] = functools.wraps(handler)(record)
    return recorded


def _manager(channel, tier: AccessTier = AccessTier.EDIT) -> tuple[Any, list[str]]:
    calls: list[str] = []
    manager: Any = object.__new__(GraphCanvasManager)
    manager.route = EditRoute(lambda: MagicMock(), lambda: level_mode(tier.satisfies, False))
    manager.channel = channel
    manager.visual_layer = MagicMock()
    manager._event_handlers = _recording_map(calls)
    return manager, calls


_EDIT_EVENTS = [
    UserDragStartEvent(nodes=["a"]),
    UserDragUpdateEvent(positions={"a": {"x": 1.0, "y": 2.0}}),
    UserDragEndEvent(nodes=["a"]),
    UserResizeEndEvent(nodeId="a", width=200.0, height=100.0, size_adapt="manual"),
    SelectionChangedEvent(selectedNodes=["a"], selectedEdges=[]),
    UserRemoveEvent(nodes=["a"], edges=[]),
    RemoveFromStageEvent(node_ids=["a"]),
    AddToStageEvent(node_ids=["a"]),
    UserPasteClipboardEvent(canvasX=0.0, canvasY=0.0, clipboardText=""),
    NodeCreateRequestEvent(registryKey="k", position={"x": 0.0, "y": 0.0}),
    EdgeCreatedEvent(sourceNodeId="a", outletPinId="o", sinkNodeId="b", inletPinId="i"),
    SyncEdgeReconnectEvent(edge_id="e", anchorNodeId="a", anchorPinId="o", anchorEnd="outlet"),
]


@pytest.mark.parametrize("event", _EDIT_EVENTS, ids=lambda e: type(e).__name__)
def test_stage_canvas_runs_every_edit_gesture_at_edit(event):
    manager, calls = _manager(STAGE)
    manager._handle_canvas_event(event)
    assert calls == [event.event_type]


def test_a_locked_stage_canvas_is_capped_at_operate_as_in_patch_view():
    for channel in (STAGE, PATCH):
        manager, calls = _manager(channel, tier=AccessTier.OPERATE)
        manager._handle_canvas_event(UserRemoveEvent(nodes=["a"], edges=[]))
        assert calls == [], channel
        manager._handle_canvas_event(SelectionChangedEvent(selectedNodes=["a"], selectedEdges=[]))
        assert calls == ["selectionChanged"], channel  # selecting is looking


# ---------------------------------------------------------------------------
# Menus
# ---------------------------------------------------------------------------


def _handlers() -> tuple[ContextMenuHandlers, MagicMock]:
    provider = MagicMock()
    handlers = ContextMenuHandlers(visual_layer=MagicMock(), provider=provider)
    return handlers, provider


def _ctx(flags: dict[str, bool]):
    """A context whose selection is every node in ``flags``, each on or off stage."""
    wrappers = {
        nid: SimpleNamespace(node=SimpleNamespace(props=SimpleNamespace(on_stage=on)))
        for nid, on in flags.items()
    }
    graph = SimpleNamespace(get_node_wrapper=wrappers.get)
    edit = SimpleNamespace(selected_nodes=set(flags), selected_edges=set(), active_graph=graph)
    data = MagicMock()
    data.__getitem__.side_effect = lambda key: edit if key is EditState else MagicMock()
    return SimpleNamespace(data=data)


def test_add_to_stage_row_shows_for_off_stage_nodes_in_either_view():
    assert AddToStageMenuPanel.poll(_ctx({"a": False})) is True
    assert AddToStageMenuPanel.poll(_ctx({"a": False, "b": True})) is True
    assert AddToStageMenuPanel.poll(_ctx({"a": True})) is False
    assert AddToStageMenuPanel.poll(_ctx({})) is False
    assert AddToStageMenuPanel.class_identity.surface is SelectionMenu


def test_remove_from_stage_row_shows_for_on_stage_nodes_in_either_view():
    assert RemoveFromStageMenuPanel.poll(_ctx({"a": True})) is True
    assert RemoveFromStageMenuPanel.poll(_ctx({"a": False, "b": True})) is True
    assert RemoveFromStageMenuPanel.poll(_ctx({"a": False})) is False
    assert RemoveFromStageMenuPanel.class_identity.surface is SelectionMenu


# ---------------------------------------------------------------------------
# Delete in stage view is the ordinary delete
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_delete_in_stage_view_deletes_the_node(graph_with_library_system, library_system):
    from haybale_testing.nodes.testbed.print_probe import PrintProbeNode

    graph = graph_with_library_system
    editor = Editor(graph, library_system.get_node_factory())
    key = PrintProbeNode.class_identity.registry_key
    wrapper = graph.create_node_wrapper(key, position=(0.0, 0.0))
    node_id = wrapper.node_id
    editor.add_to_stage([node_id])

    layer: Any = object.__new__(VisualLayerHandlers)
    layer.route = edit_route(editor)
    layer.graph = graph
    layer.channel = STAGE
    layer.node_panels = {}
    layer.is_locked = lambda _nid: False

    manager, _ = _manager(STAGE)
    manager._event_handlers = build_event_handler_map([layer])

    with patch("haybale_graph_editor.editors.graph_canvas.handlers.visual_layer.ui.notify"):
        manager._handle_canvas_event(UserRemoveEvent(nodes=[node_id], edges=[]))
        assert graph.get_node_wrapper(node_id) is None
        assert editor.undo()
        assert graph.get_node_wrapper(node_id) is not None


# --- the selection toolbar polls as in patch view ---------------------------


# --- a node leaving the stage leaves the stage canvas's selection ---------
