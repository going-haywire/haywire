"""The selection menu's commands: where the batch commands sit, what each row counts, which key it names.

A real graph editor (``tests/graph_editor/real_editor.py``) opens the menu as the browser's
right-click on a selection does, and the test reads its rows, found by their icons. The rows run
only on a selection: the menu does not open on an empty one, so their greyed forms are never drawn
there. What the Rebuild commands do is ``test_selection_toolbar_provider.py``'s.
"""

from __future__ import annotations

from typing import Any

import pytest
from nicegui import ui

from haybale_graph_editor.panels.graph.menu.selection.selection import selection_label
from haywire.api.workbench import hui
from haywire.core.signals import Copy, Delete
from haywire.ui.components.graph.event_definitions import ContextMenuSelectedEvent
from haywire.ui.components.popup.popup import Popup
from tests.graph_editor.real_editor import browser_sends, open_graph_editor
from tests.graph_editor.test_canvas_event_gating import _open_popups
from tests.graph_editor.test_selection_toolbar_provider import (
    _icon_of,
    _is_row,
    _opens_a_submenu,
    _rows,
    _submenu,
)
from tests.ui.user_wait import eventually

pytestmark = pytest.mark.integration

_PRINT = "haybale-testing:node:PrintProbeNode"
_AT: dict[str, Any] = {"screenX": 1, "screenY": 2, "canvasX": 3, "canvasY": 4}


@pytest.mark.parametrize(
    ("n_nodes", "n_edges", "shows_count"),
    [(1, 0, False), (3, 0, True), (0, 1, False), (0, 2, True), (2, 1, False), (0, 0, False)],
)
def test_selection_label_counts_a_plural_selection_of_one_kind(n_nodes, n_edges, shows_count):
    """The count is a fact the label carries; its words are free to change (CS-V6)."""
    label = selection_label("Delete", n_nodes=n_nodes, n_edges=n_edges)
    assert label.startswith("Delete")
    assert (str(n_nodes or n_edges) in label) is shows_count


async def _menu_on(user: Any, studio: Any, count: int) -> Popup:
    """Right-click a selection of ``count`` nodes; return the menu that opened."""
    opened = await open_graph_editor(user, studio, nodes=[_PRINT] * count)
    browser_sends(user, ContextMenuSelectedEvent(**_AT, selectedNodes=opened.nodes, selectedEdges=[]))
    assert await eventually(lambda: len(_open_popups(user)) == 1)
    (menu,) = _open_popups(user)
    return menu


def _submenus(within: Any, icon: str) -> list[Any]:
    """The rows under ``within`` that open a submenu and show ``icon``."""
    return [
        el for el in within.descendants() if _is_row(el) and _opens_a_submenu(el) and _icon_of(el) == icon
    ]


def _outermost(rows: list[Any]) -> Any:
    """The one row of ``rows`` no other of them holds (Develop holds Edit Source, which shares its icon)."""
    (outer,) = [row for row in rows if not any(row in list(other.descendants()) for other in rows)]
    return outer


def _texts(element: Any) -> list[str]:
    return [el.text for el in element.descendants() if getattr(el, "text", "")]


@pytest.mark.anyio
async def test_the_rebuild_commands_sit_in_the_develop_submenu(studio_user, studio):
    menu = await _menu_on(studio_user, studio, 1)

    develop = _outermost(_submenus(menu, hui.icon.node_source))
    rebuild = _submenu(menu, hui.icon.refresh)

    assert rebuild in list(develop.descendants())
    assert _rows(rebuild, hui.icon.node_status), "Revalidate is among the Rebuild commands"


@pytest.mark.anyio
async def test_copy_and_delete_count_the_nodes_they_act_on(studio_user, studio):
    menu = await _menu_on(studio_user, studio, 3)

    (copy,) = _rows(menu, hui.icon.copy)
    (delete,) = _rows(menu, hui.icon.delete)

    assert any("3" in text for text in _texts(copy))
    assert any("3" in text for text in _texts(delete))


@pytest.mark.anyio
async def test_copy_and_delete_each_show_their_own_commands_shortcut(studio_user, studio):
    """The shortcut drawn on the row is the one the keyboard command answers to."""
    menu = await _menu_on(studio_user, studio, 1)
    assert studio_user.client is not None
    with studio_user.client:
        with ui.element() as copy_keys:
            hui.key_hint(Copy)
        with ui.element() as delete_keys:
            hui.key_hint(Delete)
    assert _texts(copy_keys), "Copy has a default shortcut"
    assert _texts(copy_keys) != _texts(delete_keys)

    (copy,) = _rows(menu, hui.icon.copy)
    (delete,) = _rows(menu, hui.icon.delete)

    assert set(_texts(copy_keys)) <= set(_texts(copy))
    assert set(_texts(delete_keys)) <= set(_texts(delete))
