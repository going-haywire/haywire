"""The setting verbs of the pin menu, the selection menu and the graph's "…".

Each verb writes a saved setting of the nodes through the level's edit route: the pin's Reset
and Set to none, the selection's Fold and Detail ranks, Reset Detail, and the graph-wide Reset
Node Detail. A real graph editor (``tests/graph_editor/real_editor.py``) opens on
``SettingsProbeNode`` cards; the selection and the right-click come from the browser, and a test
clicks a row of the menu that opens, found by its icon, never its text. It then reads the
setting, the undo history, whether the document has something to save, and how the row draws
when the menu opens again.

Below edit no menu opens at all, and locking a level closes one already open
(``test_canvas_event_gating.py``), so no row is clicked below edit.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
from nicegui.testing.user_interaction import UserInteraction

from haywire.api.workbench import hui
from haywire.core.node.promotion import promote_setting
from haywire.core.types import NodeDetail
from haywire.core.types.enums import PortType
from haywire.ui.components.graph.event_definitions import (
    ContextMenuCanvasEvent,
    ContextMenuPortEvent,
    ContextMenuSelectedEvent,
    SelectionChangedEvent,
)
from haywire.ui.components.popup.popup import Popup
from tests.graph_editor.real_editor import OpenGraph, Studio, browser_sends, open_graph_editor
from tests.graph_editor.test_canvas_event_gating import _open_popups
from tests.graph_editor.test_selection_toolbar_provider import _icon_of, _is_row, _rows, _submenu
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_SETTINGS_NODE = "haybale-testing:node:SettingsProbeNode"
_AT: dict[str, Any] = {"screenX": 1, "screenY": 2, "canvasX": 3, "canvasY": 4}
_OPTIONAL = "optional_with_default"  # an OPTIONAL[INT] resting at -1, so Reset and Set to none differ


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _promoted(entry: Any) -> None:
    """A ``prepare`` promoting the first node's optional setting to a pin, as a saved graph holds it."""
    wrapper = next(iter(entry.graph.node_wrappers.values()))
    promote_setting(wrapper.node, "example", _OPTIONAL, PortType.INLET)


async def _saved(
    user: Any, studio: Studio, tmp_path: Path, count: int = 1, prepare: Any = None
) -> OpenGraph:
    """An editor over ``count`` probe nodes, its document written to ``tmp_path``: nothing to save."""
    opened = await open_graph_editor(user, studio, nodes=[_SETTINGS_NODE] * count, prepare=prepare)
    assert await eventually(lambda: opened.entry.unsaved), "the nodes' first validation"
    opened.entry.save(save_as=tmp_path / "a.haywire")
    assert not opened.entry.unsaved
    return opened


def _props(opened: OpenGraph, node: str) -> Any:
    return opened.entry.graph.get_node_wrapper(node).node.props


def _example(opened: OpenGraph) -> Any:
    """The first node's ``example`` settings, which the pin's setting belongs to."""
    return opened.entry.graph.get_node_wrapper(opened.nodes[0]).node.example


def _pin(opened: OpenGraph) -> str:
    """The id of the first node's promoted pin."""
    node = opened.entry.graph.get_node_wrapper(opened.nodes[0]).node
    (pin,) = [pid for pid, port in node.ports.items() if port.promoted]
    return pin


def _click(user: Any, element: Any) -> None:
    UserInteraction(user, {element}, None).click()


async def _popup(user: Any, *events: Any) -> Popup:
    """Send ``events`` from the browser; return the one menu that opens."""
    for menu in _open_popups(user):
        menu.close()
    for event in events:
        browser_sends(user, event)
    assert await eventually(lambda: len(_open_popups(user)) == 1)
    (menu,) = _open_popups(user)
    return menu


async def _pin_menu(user: Any, opened: OpenGraph) -> Popup:
    """Right-click the first node's promoted pin."""
    return await _popup(user, ContextMenuPortEvent(**_AT, nodeId=opened.nodes[0], portId=_pin(opened)))


async def _selection_menu(user: Any, *nodes: str) -> Popup:
    """Select ``nodes`` and right-click them."""
    selection = SelectionChangedEvent(selectedNodes=list(nodes), selectedEdges=[], activeNodeId=nodes[0])
    menu = ContextMenuSelectedEvent(**_AT, selectedNodes=list(nodes), selectedEdges=[])
    return await _popup(user, selection, menu)


def _greyed(menu: Popup, icon: str) -> bool:
    """Whether ``menu`` shows the row with ``icon``, greyed: it can be seen but not used."""
    rows = [el for el in menu.descendants() if _is_row(el) and _icon_of(el) == icon]
    assert rows, f"no row with {icon}"
    return all("hw-disabled" in el.classes for el in rows)


def _rank_row(menu: Popup, rank: NodeDetail) -> Any:
    """The row of the Detail submenu that sets ``rank``; the rows follow the ranks' order."""
    rows = _rows(_submenu(menu, hui.icon.node_detail), hui.icon.node_detail)
    assert len(rows) == len(NodeDetail)
    return rows[list(NodeDetail).index(rank)]


def _not_followed(opened: OpenGraph) -> NodeDetail:
    """A rank other than the one the nodes follow from the graph."""
    followed = _props(opened, opened.nodes[0]).detail
    return next(rank for rank in NodeDetail if rank != followed)


# ---------------------------------------------------------------------------
# the pin menu
# ---------------------------------------------------------------------------


async def test_the_pin_reset_row_puts_the_setting_back_and_greys(studio_user, studio, tmp_path):
    opened = await _saved(studio_user, studio, tmp_path, prepare=_promoted)
    _example(opened).optional_with_default = 7
    assert not _greyed(await _pin_menu(studio_user, opened), hui.icon.undo)
    opened.entry.save()

    (reset,) = _rows(await _pin_menu(studio_user, opened), hui.icon.undo)
    _click(studio_user, reset)

    assert _example(opened).optional_with_default == -1
    assert await eventually(lambda: opened.entry.unsaved)
    assert _greyed(await _pin_menu(studio_user, opened), hui.icon.undo), "nothing set locally to reset"


async def test_the_pin_set_to_none_row_clears_the_setting_and_greys(studio_user, studio, tmp_path):
    opened = await _saved(studio_user, studio, tmp_path, prepare=_promoted)

    (clear,) = _rows(await _pin_menu(studio_user, opened), hui.icon.close)
    _click(studio_user, clear)

    assert _example(opened).optional_with_default is None
    assert await eventually(lambda: opened.entry.unsaved)
    assert _greyed(await _pin_menu(studio_user, opened), hui.icon.close), "already none"


# ---------------------------------------------------------------------------
# the selection menu
# ---------------------------------------------------------------------------


async def test_folding_three_nodes_is_one_undo_step(studio_user, studio, tmp_path):
    opened = await _saved(studio_user, studio, tmp_path, count=3)
    menu = await _selection_menu(studio_user, *opened.nodes)

    (fold,) = _rows(menu, hui.icon.node_collapse)
    _click(studio_user, fold)

    assert [_props(opened, n).collapsed for n in opened.nodes] == [True] * 3
    assert await eventually(lambda: opened.entry.unsaved)
    assert opened.entry.editor.undo()
    assert [_props(opened, n).collapsed for n in opened.nodes] == [False] * 3
    assert not opened.entry.editor.can_undo(), "the three folds were one step"


async def test_a_rank_on_three_nodes_is_one_undo_step(studio_user, studio, tmp_path):
    opened = await _saved(studio_user, studio, tmp_path, count=3)
    followed = _props(opened, opened.nodes[0]).detail
    rank = _not_followed(opened)
    menu = await _selection_menu(studio_user, *opened.nodes)

    _click(studio_user, _rank_row(menu, rank))

    assert [_props(opened, n).detail for n in opened.nodes] == [rank] * 3
    assert await eventually(lambda: opened.entry.unsaved)
    assert opened.entry.editor.undo()
    assert [_props(opened, n).detail for n in opened.nodes] == [followed] * 3
    assert not opened.entry.editor.can_undo(), "the three ranks were one step"


async def test_reset_detail_makes_each_selected_node_follow_the_graph(studio_user, studio, tmp_path):
    opened = await _saved(studio_user, studio, tmp_path, count=3)
    a, b, c = opened.nodes
    followed = _props(opened, a).detail
    rank = _not_followed(opened)
    _click(studio_user, _rank_row(await _selection_menu(studio_user, a, b, c), rank))
    opened.entry.save()
    opened.entry.editor.history_manager.clear()

    menu = await _selection_menu(studio_user, a, b)
    (reset,) = _rows(_submenu(menu, hui.icon.node_detail), hui.icon.reset)
    _click(studio_user, reset)

    assert [_props(opened, n).detail for n in opened.nodes] == [followed, followed, rank]
    assert await eventually(lambda: opened.entry.unsaved)
    assert opened.entry.editor.undo()
    assert not opened.entry.editor.can_undo(), "the two resets were one step"
    assert [_props(opened, n).detail for n in opened.nodes] == [rank] * 3


# ---------------------------------------------------------------------------
# the graph's "…": Reset Node Detail
# ---------------------------------------------------------------------------


async def _reset_node_detail(user: Any) -> None:
    """Right-click the canvas and click Reset Node Detail in the "…" of the menu."""
    (row,) = _rows(await _popup(user, ContextMenuCanvasEvent(**_AT)), hui.icon.reset)
    _click(user, row)


async def test_reset_node_detail_makes_every_node_follow_the_graph_and_says_how_many(
    studio_user, studio, tmp_path
):
    opened = await _saved(studio_user, studio, tmp_path, count=3)
    a, b, _c = opened.nodes
    followed = _props(opened, a).detail
    rank = _not_followed(opened)
    _click(studio_user, _rank_row(await _selection_menu(studio_user, a, b), rank))
    opened.entry.save()
    opened.entry.editor.history_manager.clear()

    await _reset_node_detail(studio_user)

    assert [_props(opened, n).detail for n in opened.nodes] == [followed] * 3
    assert await eventually(lambda: opened.entry.unsaved)
    (told,) = studio_user.notify.messages
    assert re.findall(r"\d+", told) == ["2"], "the two nodes that had a rank of their own"
    assert opened.entry.editor.undo()
    assert not opened.entry.editor.can_undo(), "the two resets were one step"
    assert [_props(opened, n).detail for n in opened.nodes] == [rank, rank, followed]


async def test_reset_node_detail_with_nothing_to_reset_says_so_and_changes_nothing(
    studio_user, studio, tmp_path
):
    opened = await _saved(studio_user, studio, tmp_path, count=2)

    await _reset_node_detail(studio_user)

    (told,) = studio_user.notify.messages
    assert re.findall(r"\d+", told) == [], "no count: nothing was reset"
    assert not opened.entry.editor.can_undo()
    assert not opened.entry.unsaved
