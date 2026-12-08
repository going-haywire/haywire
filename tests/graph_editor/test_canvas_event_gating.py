"""The level mode gates canvas events, the context menu and the selection toolbar."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest

from haybale_graph_editor.editors.graph_canvas.event_handlers import (
    build_event_handler_map,
    handler_requires,
    handles_event,
)
from haybale_graph_editor.editors.graph_canvas.graph_canvas_manager import GraphCanvasManager
from haybale_graph_editor.editors.graph_canvas.handlers import selection as selection_module
from haybale_graph_editor.editors.graph_canvas.handlers.context_menu import ContextMenuHandlers
from haybale_graph_editor.editors.graph_canvas.handlers.selection import SelectionHandlers
from haybale_graph_editor.editors.graph_canvas.handlers.visual_layer import VisualLayerHandlers
from haybale_graph_editor.states.edit_state import EditState
from haywire.core.access import LevelMode
from haywire.core.graph.edit_route import EditRoute
from haywire.ui.components.graph.event_definitions import (
    ContextMenuCanvasEvent,
    ContextMenuEdgeEvent,
    ContextMenuPortEvent,
    ContextMenuSelectedEvent,
    ContextMenuSurfaceEvent,
    EnterGroupEvent,
    SelectionChangedEvent,
    UserCopySelectedEvent,
    UserDragEndEvent,
    UserRemoveEvent,
    UserResizeEndEvent,
)

pytestmark = pytest.mark.unit


class _Stub:
    """Handler source recording what reached it."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    @handles_event(UserRemoveEvent)
    def remove(self, event: Any) -> None:
        self.calls.append("remove")

    @handles_event(UserDragEndEvent)
    def drag_end(self, event: Any) -> None:
        self.calls.append("drag_end")

    @handles_event(UserResizeEndEvent)
    def resize_end(self, event: Any) -> None:
        self.calls.append("resize_end")

    @handles_event(SelectionChangedEvent, requires=LevelMode.VIEW)
    def selection(self, event: Any) -> None:
        self.calls.append("selection")


def _manager(mode: LevelMode) -> tuple[Any, _Stub]:
    """A GraphCanvasManager with only what ``_handle_canvas_event`` reads."""
    manager: Any = object.__new__(GraphCanvasManager)
    manager.route = EditRoute(lambda: MagicMock(), lambda: mode)
    manager.visual_layer = MagicMock()
    stub = _Stub()
    manager._event_handlers = build_event_handler_map([stub])
    return manager, stub


@pytest.mark.parametrize("mode", [LevelMode.VIEW, LevelMode.OPERATE])
def test_unmarked_handlers_need_edit(mode):
    manager, stub = _manager(mode)
    manager._handle_canvas_event(UserRemoveEvent(nodes=["a"], edges=[]))
    assert stub.calls == []


@pytest.mark.parametrize("mode", list(LevelMode))
def test_view_handlers_run_in_every_mode(mode):
    manager, stub = _manager(mode)
    manager._handle_canvas_event(SelectionChangedEvent(selectedNodes=["a"], selectedEdges=[]))
    assert stub.calls == ["selection"]


@pytest.mark.parametrize("mode", [LevelMode.VIEW, LevelMode.OPERATE])
def test_refused_drag_end_resyncs_positions(mode):
    manager, stub = _manager(mode)
    manager._handle_canvas_event(UserDragEndEvent(nodes=["a", "b"]))
    assert stub.calls == []
    manager.visual_layer.resync_positions.assert_called_once_with(["a", "b"])


@pytest.mark.parametrize("mode", [LevelMode.VIEW, LevelMode.OPERATE])
def test_refused_resize_end_resyncs_position_and_size(mode):
    manager, stub = _manager(mode)
    manager._handle_canvas_event(
        UserResizeEndEvent(nodeId="a", width=200.0, height=100.0, size_adapt="manual")
    )
    assert stub.calls == []
    manager.visual_layer.resync_positions.assert_called_once_with(["a"])
    manager.visual_layer.resync_size.assert_called_once_with("a")


_MENU_EVENTS = [
    ContextMenuCanvasEvent(screenX=1, screenY=2, canvasX=3, canvasY=4),
    ContextMenuEdgeEvent(screenX=1, screenY=2, canvasX=3, canvasY=4, edge_id="e"),
    ContextMenuSelectedEvent(
        screenX=1, screenY=2, canvasX=3, canvasY=4, selectedNodes=["a"], selectedEdges=[]
    ),
    ContextMenuSurfaceEvent(screenX=1, screenY=2, canvasX=3, canvasY=4, nodeId="a", surfaceId="s"),
    ContextMenuPortEvent(screenX=1, screenY=2, canvasX=3, canvasY=4, nodeId="a", portId="p"),
]
_MENU_INTENTS = (
    "on_canvas_context",
    "on_edge_context",
    "on_selection_context",
    "on_surface_context",
    "on_port_context",
)


def _menu_manager(mode: LevelMode) -> tuple[Any, MagicMock]:
    """A manager whose handler map holds the real ``process_context_menu`` over a mock provider."""
    manager, _ = _manager(mode)
    provider = MagicMock()
    handlers = ContextMenuHandlers(visual_layer=MagicMock(), provider=provider)
    manager._event_handlers = build_event_handler_map([handlers])
    return manager, provider


@pytest.mark.parametrize("mode", [LevelMode.VIEW, LevelMode.OPERATE])
@pytest.mark.parametrize("event", _MENU_EVENTS)
def test_no_menu_below_edit(mode, event):
    manager, provider = _menu_manager(mode)
    manager._handle_canvas_event(event)
    for name in _MENU_INTENTS:
        getattr(provider, name).assert_not_called()


@pytest.mark.parametrize(("mode", "runs"), [(LevelMode.OPERATE, False), (LevelMode.EDIT, True)])
def test_a_handler_without_the_marker_needs_edit(mode, runs):
    called: list[str] = []

    class _Unmarked:
        def remove(self, event: Any) -> None:
            called.append("remove")

    source = _Unmarked()
    # Classes marked, no mode marker: the dispatcher treats it as EDIT.
    setattr(_Unmarked.remove, "_handles_event_classes", (UserRemoveEvent,))  # noqa: B010
    manager, _ = _manager(mode)
    manager._event_handlers = build_event_handler_map([source])
    assert handler_requires(manager._event_handlers["userRemove"]) is LevelMode.EDIT

    manager._handle_canvas_event(UserRemoveEvent(nodes=["a"], edges=[]))

    assert called == (["remove"] if runs else [])


def _selection_manager(mode: LevelMode) -> tuple[Any, SimpleNamespace, MagicMock]:
    """A canvas manager over a real ``SelectionHandlers``, plus the session's EditState and session."""
    edit_state = SimpleNamespace(
        active_node=None, active_edge=None, selected_nodes=set(), selected_edges=set(), clipboard=None
    )
    session = MagicMock()
    session.context.data = {EditState: edit_state}
    session.context.active_component = None
    graph = MagicMock()
    graph.get_node_wrapper.side_effect = lambda node_id: SimpleNamespace(
        node_id=node_id, registry_key="lib:node:Blur"
    )
    manager: Any = object.__new__(GraphCanvasManager)
    manager.route = EditRoute(lambda: MagicMock(), lambda: mode)
    manager.visual_layer = MagicMock()
    selection = SelectionHandlers(graph=graph, route=manager.route, session_id="s1", session=session)
    manager._event_handlers = build_event_handler_map([selection])
    return manager, SimpleNamespace(state=edit_state, selection=selection), session


@pytest.mark.parametrize("mode", list(LevelMode))
def test_a_selection_change_is_taken_in_every_mode(mode):
    """A view or operate session selects, so Component Docs follows the clicked node."""
    manager, parts, session = _selection_manager(mode)
    manager._handle_canvas_event(
        SelectionChangedEvent(selectedNodes=["n1"], selectedEdges=[], activeNodeId="n1")
    )
    assert parts.state.selected_nodes == {"n1"}
    assert parts.state.active_node is not None
    assert session.context.active_component == "lib:node:Blur"


@pytest.mark.parametrize("mode", [LevelMode.VIEW, LevelMode.OPERATE])
def test_copy_is_refused_below_edit(mode, monkeypatch):
    manager, parts, _ = _selection_manager(mode)
    monkeypatch.setattr(selection_module, "build_clipboard_payload", MagicMock())
    manager._handle_canvas_event(UserCopySelectedEvent(selectedNodes=["n1"], selectedEdges=[]))
    assert parts.state.clipboard is None
    selection_module.build_clipboard_payload.assert_not_called()  # type: ignore[attr-defined]


def _enter_group_manager(mode: LevelMode) -> tuple[Any, Any]:
    """A manager whose handler map holds the real ``process_enter_group``."""
    manager, _ = _manager(mode)
    layer: Any = object.__new__(VisualLayerHandlers)
    layer.context = MagicMock()
    layer.graph = SimpleNamespace(graph_id="doc_graph")
    manager._event_handlers = build_event_handler_map([layer])
    return manager, layer


def test_enter_group_needs_operate():
    from haywire.core.signals import SubgraphNavigation

    view, view_layer = _enter_group_manager(LevelMode.VIEW)
    view._handle_canvas_event(EnterGroupEvent(node_id="GraphNode_1"))
    view_layer.context.session.publish.assert_not_called()

    operate, operate_layer = _enter_group_manager(LevelMode.OPERATE)
    operate._handle_canvas_event(EnterGroupEvent(node_id="GraphNode_1"))
    (signal,), _ = operate_layer.context.session.publish.call_args
    assert isinstance(signal, SubgraphNavigation)
    assert signal.node_id == "GraphNode_1"
