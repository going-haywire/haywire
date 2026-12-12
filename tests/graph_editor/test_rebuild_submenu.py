"""The selection menu's "Rebuild" row: a live submenu over Redraw, Revalidate and Reset.

The part that fails silently is the row's own state: a hosting row greys itself once its body is
drawn if the body counted no row (``SubmenuRow.__exit__``), and a greyed row does not open in the
browser, so its three commands are out of reach though still drawn. A real graph editor
(``tests/graph_editor/real_editor.py``) opens the menu as the browser's right-click does, and a test
reads the row and its body, found by their icons. What each command does is
``test_selection_toolbar_provider.py``'s (``test_a_rebuild_row_asks_the_graph_for_its_own_pass``,
``test_the_rebuild_reset_row_resets_the_selection_as_one_step``).
"""

from __future__ import annotations

from typing import Any

import pytest

from haywire.api.workbench import hui
from haywire.ui.components.graph.event_definitions import ContextMenuSelectedEvent, SelectionChangedEvent
from tests.graph_editor.real_editor import browser_sends, open_graph_editor
from tests.graph_editor.test_canvas_event_gating import _open_popups
from tests.graph_editor.test_selection_toolbar_provider import _icon_of, _is_row, _opens_a_submenu, _submenu
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_PRINT = "haybale-testing:node:PrintProbeNode"
_AT: dict[str, Any] = {"screenX": 1, "screenY": 2, "canvasX": 3, "canvasY": 4}


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


async def test_the_rebuild_row_is_live_and_holds_its_three_commands(studio_user, studio):
    opened = await open_graph_editor(studio_user, studio, nodes=[_PRINT])
    node = opened.nodes[0]
    browser_sends(
        studio_user, SelectionChangedEvent(selectedNodes=[node], selectedEdges=[], activeNodeId=node)
    )
    browser_sends(studio_user, ContextMenuSelectedEvent(**_AT, selectedNodes=[node], selectedEdges=[]))
    assert await eventually(lambda: len(_open_popups(studio_user)) == 1)
    (menu,) = _open_popups(studio_user)

    row = _submenu(menu, hui.icon.refresh)

    assert "hw-disabled" not in row.classes, "a greyed row does not open"
    commands = [el for el in row.descendants() if _is_row(el) and not _opens_a_submenu(el)]
    assert [_icon_of(el) for el in commands] == [hui.icon.refresh, hui.icon.node_status, hui.icon.reset]
    assert not [el for el in commands if "hw-disabled" in el.classes]
