"""The "Trim Canvas" shortcut on the canvas menu's toolbar, its provider verb, and its handler."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

from haybale_graph_editor.editors.graph_canvas.handlers.selection import SelectionHandlers
from haybale_graph_editor.panels.graph.menu.graph.context import TrimCanvasPanel
from haybale_graph_editor.states.edit_state import EditState
from haywire.core.node.layout import PATCH, STAGE
from haywire.ui.components.graph.event_definitions import TrimCanvasEvent
from tests.conftest import edit_route


def _ctx(graph: Any) -> Any:
    data = MagicMock()
    data.__getitem__.side_effect = lambda key: (
        SimpleNamespace(active_graph=graph) if key is EditState else MagicMock()
    )
    return SimpleNamespace(data=data)


def _handlers(editor: Any, positions: dict, channel=PATCH) -> tuple[SelectionHandlers, MagicMock, MagicMock]:
    graph = MagicMock()
    graph.trimmed_positions.return_value = positions
    visual_layer = MagicMock()
    handlers = SelectionHandlers(
        graph=graph,
        route=edit_route(editor),
        session_id="t",
        visual_layer=visual_layer,
        channel=channel,
    )
    return handlers, graph, visual_layer


def test_the_panel_shows_only_for_a_graph_with_nodes() -> None:
    assert TrimCanvasPanel.poll(_ctx(None)) is False
    assert TrimCanvasPanel.poll(_ctx(SimpleNamespace(node_wrappers={}))) is False
    assert TrimCanvasPanel.poll(_ctx(SimpleNamespace(node_wrappers={"a": object()}))) is True


def test_a_trim_moves_the_trimmed_positions_then_fits_after_validation() -> None:
    editor = MagicMock()
    positions = {"a": {"x": 1.0, "y": 2.0}}
    handlers, graph, visual_layer = _handlers(editor, positions)
    handlers.process_trim(TrimCanvasEvent())
    graph.trimmed_positions.assert_called_once_with(PATCH)
    editor.move_nodes_to.assert_called_once_with(positions, PATCH)
    visual_layer.fit_view_after_validation.assert_called_once_with()
    visual_layer.fit_view.assert_not_called()


def test_a_stage_canvas_declines_to_trim() -> None:
    editor = MagicMock()
    handlers, graph, visual_layer = _handlers(editor, {"a": {"x": 1.0, "y": 2.0}}, channel=STAGE)
    with patch("haybale_graph_editor.editors.graph_canvas.handlers.selection.ui.notify") as notify:
        handlers.process_trim(TrimCanvasEvent())
    editor.move_nodes_to.assert_not_called()
    visual_layer.fit_view.assert_not_called()
    notify.assert_called_once()
