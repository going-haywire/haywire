"""``GraphCanvasManager.center_on_node`` pans the canvas to a node's card; a reveal uses it."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest

from haybale_graph_editor.editors.graph_canvas.graph_canvas_manager import GraphCanvasManager


class TestCentreOnNode:
    """``center_on_node`` pans this canvas to the node's centre, in the canvas's own channel."""

    def _manager(self, props: Any, *, shown: bool = True, channel: Any = None) -> Any:
        from haywire.core.node.layout import PATCH

        manager: Any = object.__new__(GraphCanvasManager)
        manager.channel = channel or PATCH
        wrapper = SimpleNamespace(node=SimpleNamespace(props=props))
        manager.graph = SimpleNamespace(get_node_wrapper=lambda node_id: wrapper if shown else None)
        manager.visual_layer = SimpleNamespace(shows_node=lambda node_id: shown)
        manager.zoom_container = MagicMock()
        return manager

    @pytest.mark.unit
    def test_a_node_this_canvas_does_not_show_leaves_the_viewport(self):
        manager = self._manager(SimpleNamespace(), shown=False)

        manager.center_on_node("n1")

        manager.zoom_container.center_on.assert_not_called()
