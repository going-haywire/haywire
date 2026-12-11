"""The "Arrange" submenu of the selection menu: the four verbs that change the order nodes paint in.

A real graph editor (``tests/graph_editor/real_editor.py``) opens on three nodes, which paint in
the order they were added. The selection and the right-click come from the browser as the
canvas's Vue component sends them; a test clicks a row of the menu that opens and reads the paint
order of the view. Rows are found by their icon, never their text.
"""

from __future__ import annotations

from typing import Any

import pytest

from haywire.api.workbench import hui
from haywire.core.graph.stacking import stacking_order
from haywire.core.node.layout import PATCH, STAGE
from tests.graph_editor.real_editor import OpenGraph, open_graph_editor
from tests.graph_editor.test_graph_editor_views import _on_stage, _view_on_screen
from tests.graph_editor.test_layout_submenu import _ADD, _click, _menu, _row
from tests.graph_editor.test_selection_toolbar_provider import _icon_of, _is_row, _toolbar
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


async def _opened(user: Any, studio: Any, *, stage: bool = False) -> tuple[OpenGraph, dict[str, str]]:
    """An editor over ``x``, ``y``, ``z``, painting in that order; the second item maps them to ids."""
    prepare = _on_stage(0, 1, 2, open_view="stage") if stage else None
    opened = await open_graph_editor(user, studio, nodes=[_ADD] * 3, prepare=prepare)
    opened.entry.graph.force_validation()  # the studio's tick has run since the graph was made
    return opened, dict(zip("xyz", opened.nodes, strict=True))


def _order(opened: OpenGraph, ids: dict[str, str], channel: Any = PATCH) -> str:
    """The view's paint order, bottom first, as the letters of the nodes."""
    letters = {node: letter for letter, node in ids.items()}
    return "".join(letters[node] for node in stacking_order(opened.entry.graph, channel))


@pytest.mark.parametrize(
    ("icon", "moving", "order"),
    [
        (hui.icon.bring_to_front, "x", "yzx"),
        (hui.icon.bring_forward, "x", "yxz"),
        (hui.icon.send_backward, "z", "xzy"),
        (hui.icon.send_to_back, "z", "zxy"),
    ],
)
async def test_an_arrange_row_moves_the_node_its_way_in_the_paint_order(
    studio_user, studio, icon, moving, order
):
    opened, ids = await _opened(studio_user, studio)
    assert _order(opened, ids) == "xyz"
    menu = await _menu(studio_user, ids[moving])

    _click(studio_user, _row(menu, hui.icon.arrange, icon))

    assert await eventually(lambda: _order(opened, ids) == order)


async def test_on_the_stage_a_row_changes_the_order_of_the_stage_only(studio_user, studio):
    opened, ids = await _opened(studio_user, studio, stage=True)
    assert _view_on_screen(studio_user) == "stage"
    menu = await _menu(studio_user, ids["x"])

    _click(studio_user, _row(menu, hui.icon.arrange, hui.icon.bring_to_front))

    assert await eventually(lambda: _order(opened, ids, STAGE) == "yzx")
    assert _order(opened, ids) == "xyz"


async def test_the_toolbar_offers_the_same_rows(studio_user, studio):
    opened, ids = await _opened(studio_user, studio)
    toolbar = await _toolbar(studio_user, ids["x"])

    _click(studio_user, _row(toolbar, hui.icon.arrange, hui.icon.bring_to_front))

    assert await eventually(lambda: _order(opened, ids) == "yzx")


async def test_a_selection_of_edges_only_has_the_arrange_row_greyed(studio_user, studio):
    """Only nodes paint in an order; the row is still shown, so the menu keeps its shape."""
    opened, ids = await _opened(studio_user, studio)
    assert opened.entry.editor.create_edge(ids["x"], "result", ids["y"], "value_a")
    (edge,) = opened.entry.graph.edge_wrappers

    menu = await _menu(studio_user, edges=(edge,))

    (row,) = [el for el in menu.descendants() if _is_row(el) and _icon_of(el) == hui.icon.arrange]
    assert "hw-disabled" in row.classes
