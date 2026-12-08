"""Tests for the unified SelectionMenu command panels (count-aware labels,
batch redraw/revalidate/reset, poll contracts).
"""

from __future__ import annotations

from typing import Any, cast
from unittest.mock import MagicMock

import pytest

from haybale_graph_editor.panels.graph.menu.selection.rebuild import (
    RebuildSelectionMenuPanel as RebuildSelectionPanel,
)
from haybale_graph_editor.panels.graph.menu.selection.rebuild import (
    RedrawSelectionMenuPanel as RedrawSelectionPanel,
)
from haybale_graph_editor.panels.graph.menu.selection.rebuild import (
    ResetSelectionMenuPanel as ResetSelectionPanel,
)
from haybale_graph_editor.panels.graph.menu.selection.rebuild import (
    RevalidateSelectionMenuPanel as RevalidateSelectionPanel,
)
from haybale_graph_editor.panels.graph.menu.selection.selection import (
    DeleteSelectionMenuPanel as DeleteSelectionPanel,
)
from haybale_graph_editor.panels.graph.menu.selection.selection import (
    selection_label,
)


def test_rebuild_panel_polls_like_the_commands_it_hosts():
    assert RebuildSelectionPanel.poll(_ctx_with_selection(["n1"], [])) is True
    assert RebuildSelectionPanel.poll(_ctx_with_selection([], [])) is False


def test_selection_label_mixed_falls_back_to_selection():
    assert selection_label("Delete", n_nodes=2, n_edges=1) == "Delete Selection"


def _ctx_with_selection(nodes, edges):
    """Minimal SessionContext stub exposing data[EditState] -> selection sets."""
    from types import SimpleNamespace

    edit = SimpleNamespace(selected_nodes=set(nodes), selected_edges=set(edges), active_node=None)
    data = MagicMock()
    data.__getitem__.return_value = edit
    return SimpleNamespace(data=data)


def test_batch_panels_poll_true_when_nodes_selected():
    ctx = _ctx_with_selection(["n1"], [])
    assert RedrawSelectionPanel.poll(ctx) is True
    assert RevalidateSelectionPanel.poll(ctx) is True
    assert ResetSelectionPanel.poll(ctx) is True


@pytest.mark.parametrize("disabled", [False, True])
def test_copy_and_delete_rows_carry_their_keyboard_command(monkeypatch, disabled):
    """Both forms of the Copy/Delete rows name the command whose shortcut they show."""
    import haybale_graph_editor.panels.graph.menu.selection.selection as sa
    from haybale_graph_editor.panels.graph.menu.selection.selection import (
        CopySelectionMenuPanel as CopySelectionPanel,
    )
    from haywire.core.signals import Copy, Delete

    commands = []

    class _FakeLayout:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def _fake_menu_row(label, **kwargs):
        commands.append(kwargs.get("command"))

    monkeypatch.setattr(sa.hui, "menu_row", _fake_menu_row)

    ctx = _ctx_with_selection([] if disabled else ["n1"], [])
    for panel_cls in (CopySelectionPanel, DeleteSelectionPanel):
        panel = panel_cls()
        panel.actions = MagicMock()
        draw = panel.draw_disabled if disabled else panel.draw
        draw(ctx, cast(Any, _FakeLayout()))

    assert commands == [Copy, Delete]
