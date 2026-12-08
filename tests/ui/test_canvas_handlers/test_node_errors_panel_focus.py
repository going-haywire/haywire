"""The two node-errors panels sit on different surfaces.

The menu one is on ``SelectionMenu`` (the unified right-click menu); the
inspector one stays on ``NodeInspector``. With the display/action fork gone,
the surface id is the only thing keeping them apart — which is precisely the
double duty the Edge and Canvas splits had to resolve.
"""

from __future__ import annotations

from unittest.mock import MagicMock

from haybale_graph_editor.panels.graph.menu.selection.selection import (
    NodeErrorsSelectionMenuPanel as ContextMenuNodeErrorsPanel,
)


def _ctx_with_active_node(node):
    from types import SimpleNamespace

    edit = SimpleNamespace(active_node=node)
    data = MagicMock()
    data.__getitem__.return_value = edit
    return SimpleNamespace(data=data)


def test_context_menu_errors_panel_polls_on_active_node_errors():
    """Scoped to the primary (active) node's errors, not an aggregate."""
    node = MagicMock()
    node.state.get_errors.return_value = ["boom"]
    ctx = _ctx_with_active_node(node)
    assert ContextMenuNodeErrorsPanel.poll(ctx) is True

    node.state.get_errors.return_value = []
    assert ContextMenuNodeErrorsPanel.poll(ctx) is False

    ctx_none = _ctx_with_active_node(None)
    assert ContextMenuNodeErrorsPanel.poll(ctx_none) is False
