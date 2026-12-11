"""The Layout and Select submenus of the selection menu, and Arrange All in the graph's "…".

A real graph editor (``tests/graph_editor/real_editor.py``) opens on a chain ``a → b → c`` of
nodes, scattered so that a layout moves them. The selection and the right-click come from the
browser as the canvas's Vue component sends them; a test clicks a row of the menu that opens and
reads where the nodes went and what is selected. Rows are found by their icon, never their text.
"""

from __future__ import annotations

from typing import Any

import pytest
from nicegui.testing.user_interaction import UserInteraction

from haybale_graph_editor.states.edit_state import EditState
from haywire.api.workbench import hui
from haywire.core.node.layout import PATCH, STAGE
from haywire.ui.components.graph.event_definitions import (
    ContextMenuCanvasEvent,
    ContextMenuSelectedEvent,
    SelectionChangedEvent,
)
from haywire.ui.components.popup.popup import Popup
from tests.graph_editor.real_editor import OpenGraph, browser_sends, open_graph_editor
from tests.graph_editor.test_canvas_event_gating import _open_popups
from tests.graph_editor.test_graph_editor_views import _on_stage, _view_on_screen
from tests.graph_editor.test_selection_toolbar_provider import (
    _icon_of,
    _is_row,
    _opens_a_submenu,
    _rows,
    _submenu,
    _toolbar,
)
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_ADD = "haybale-testing:node:AddFloatProbeNode"
_AT: dict[str, Any] = {"screenX": 1, "screenY": 2, "canvasX": 3, "canvasY": 4}
_SCATTERED = [(10.0, 10.0), (900.0, 700.0), (40.0, 1400.0)]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _chain(*, locked: str = "", off_stage: str = "", stage: bool = False) -> Any:
    """A ``prepare`` wiring ``a → b → c``, scattering them, and locking or staging some by letter."""

    def prepare(entry: Any) -> None:
        a, b, c = entry.graph.node_wrappers
        assert entry.editor.create_edge(a, "result", b, "value_a")
        assert entry.editor.create_edge(b, "result", c, "value_a")
        for letter, wrapper, (x, y) in zip(
            "abc", entry.graph.node_wrappers.values(), _SCATTERED, strict=True
        ):
            wrapper.node.props.posX, wrapper.node.props.posY = x, y
            wrapper.node.props.locked = letter in locked
            wrapper.node.props.on_stage = letter not in off_stage
        if stage:
            _on_stage(open_view="stage")(entry)
        entry.editor.history_manager.clear()

    return prepare


async def _opened(user: Any, studio: Any, **chain: Any) -> tuple[OpenGraph, dict[str, str]]:
    """An editor over the chain; the second item maps ``a``, ``b``, ``c`` to their node ids."""
    opened = await open_graph_editor(user, studio, nodes=[_ADD] * 3, prepare=_chain(**chain))
    opened.entry.graph.force_validation()  # the studio's tick has run since the graph was made
    return opened, dict(zip("abc", opened.nodes, strict=True))


def _edges(opened: OpenGraph) -> dict[str, str]:
    """The chain's edge ids: ``ab`` and ``bc``."""
    ab, bc = opened.entry.graph.edge_wrappers
    return {"ab": ab, "bc": bc}


async def _menu(user: Any, *nodes: str, edges: tuple[str, ...] = ()) -> Popup:
    """Select ``nodes`` (and ``edges``) and right-click them; return the menu that opens."""
    selection = SelectionChangedEvent(
        selectedNodes=list(nodes), selectedEdges=list(edges), activeNodeId=nodes[0] if nodes else ""
    )
    browser_sends(user, selection)
    browser_sends(
        user, ContextMenuSelectedEvent(**_AT, selectedNodes=list(nodes), selectedEdges=list(edges))
    )
    assert await eventually(lambda: len(_open_popups(user)) == 1)
    (menu,) = _open_popups(user)
    return menu


def _row(within: Any, submenu: str, icon: str) -> Any:
    (row,) = _rows(_submenu(within, submenu), icon)
    return row


def _click(user: Any, element: Any) -> None:
    UserInteraction(user, {element}, None).click()


def _at(opened: OpenGraph, node: str, channel: Any = PATCH) -> tuple[float, float]:
    return opened.entry.graph.get_node_wrapper(node).node.props.get_position(channel)


def _everywhere(opened: OpenGraph) -> dict[str, Any]:
    """Where each node is, in the patch and on the stage."""
    return {n: (_at(opened, n), _at(opened, n, STAGE)) for n in opened.nodes}


def _selected(opened: OpenGraph) -> tuple[set[str], set[str]]:
    edit = opened.session.context.data[EditState]
    return set(edit.selected_nodes), set(edit.selected_edges)


def _live(menu: Any, submenu: str) -> set[str]:
    """The icons of the rows in ``submenu`` that can be clicked."""
    icons = (
        hui.icon.arrange_flow,
        hui.icon.arrange_downstream,
        hui.icon.arrange_upstream,
        hui.icon.rotate_clockwise,
        hui.icon.rotate_counter_clockwise,
        hui.icon.select_downstream,
        hui.icon.select_upstream,
    )
    opens = [
        el for el in menu.descendants() if _is_row(el) and _opens_a_submenu(el) and _icon_of(el) == submenu
    ]
    return {icon for icon in icons if opens and _rows(_submenu(menu, submenu), icon)}


def _greyed(menu: Any, icon: str) -> bool:
    """Whether ``menu`` shows the row with ``icon`` greyed, so it can be seen but not used."""
    return any(
        _is_row(el) and _icon_of(el) == icon and "hw-disabled" in el.classes for el in menu.descendants()
    )


# ---------------------------------------------------------------------------
# what the submenus offer
# ---------------------------------------------------------------------------


async def test_one_node_is_offered_every_flow_verb_and_no_rotate(studio_user, studio):
    _, ids = await _opened(studio_user, studio)

    menu = await _menu(studio_user, ids["b"])

    assert _live(menu, hui.icon.layout) == {
        hui.icon.arrange_flow,
        hui.icon.arrange_downstream,
        hui.icon.arrange_upstream,
    }, "one card turns in place"
    assert _greyed(menu, hui.icon.rotate_clockwise)
    assert _greyed(menu, hui.icon.rotate_counter_clockwise)
    assert _live(menu, hui.icon.select_flow) == {hui.icon.select_downstream, hui.icon.select_upstream}


async def test_two_nodes_are_offered_arrange_flow_and_rotate_and_no_select(studio_user, studio):
    """Downstream, upstream and Select start from one node; with two there is no one to start from."""
    _, ids = await _opened(studio_user, studio)

    menu = await _menu(studio_user, ids["a"], ids["b"])

    assert _live(menu, hui.icon.layout) == {
        hui.icon.arrange_flow,
        hui.icon.rotate_clockwise,
        hui.icon.rotate_counter_clockwise,
    }
    assert _greyed(menu, hui.icon.arrange_downstream)
    assert _greyed(menu, hui.icon.arrange_upstream)
    assert _live(menu, hui.icon.select_flow) == set()
    assert _greyed(menu, hui.icon.select_flow)


async def test_a_selected_edge_leaves_nothing_to_select_from(studio_user, studio):
    opened, ids = await _opened(studio_user, studio)

    menu = await _menu(studio_user, ids["b"], edges=(_edges(opened)["ab"],))

    assert _live(menu, hui.icon.select_flow) == set()
    assert _greyed(menu, hui.icon.select_flow)


# ---------------------------------------------------------------------------
# Layout
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("icon", "covers", "edges"),
    [
        (hui.icon.arrange_downstream, "bc", {"bc"}),
        (hui.icon.arrange_upstream, "ab", {"ab"}),
        (hui.icon.arrange_flow, "abc", {"ab", "bc"}),
    ],
)
async def test_an_arrange_row_lays_out_its_side_of_the_node_and_selects_it(
    studio_user, studio, icon, covers, edges
):
    """The node the arrange starts from stays put; the nodes it covers move, and end up selected."""
    opened, ids = await _opened(studio_user, studio)
    before = {n: _at(opened, n) for n in opened.nodes}
    menu = await _menu(studio_user, ids["b"])

    _click(studio_user, _row(menu, hui.icon.layout, icon))

    assert await eventually(lambda: _selected(opened)[0] == {ids[n] for n in covers})
    assert _selected(opened)[1] == {_edges(opened)[e] for e in edges}
    moved = {n for n in "abc" if _at(opened, ids[n]) != before[ids[n]]}
    assert moved == set(covers) - {"b"}


async def test_an_arrange_leaves_a_locked_node_where_it_is_and_unselected(studio_user, studio):
    opened, ids = await _opened(studio_user, studio, locked="c")
    where = _at(opened, ids["c"])
    menu = await _menu(studio_user, ids["a"])

    _click(studio_user, _row(menu, hui.icon.layout, hui.icon.arrange_flow))

    assert await eventually(lambda: _selected(opened) == ({ids["a"], ids["b"]}, {_edges(opened)["ab"]}))
    assert _at(opened, ids["c"]) == where


def _two_pairs(entry: Any) -> None:
    """A ``prepare`` wiring two flows of their own, ``a → b`` and ``c → d``, scattered."""
    a, b, c, d = entry.graph.node_wrappers.values()
    assert entry.editor.create_edge(a.node_id, "result", b.node_id, "value_a")
    assert entry.editor.create_edge(c.node_id, "result", d.node_id, "value_a")
    for wrapper, (x, y) in zip((a, b, c, d), [*_SCATTERED, (1500.0, 30.0)], strict=True):
        wrapper.node.props.posX, wrapper.node.props.posY = x, y
    entry.editor.history_manager.clear()


async def test_arrange_flow_over_two_nodes_lays_out_both_flows_as_one_step(studio_user, studio):
    opened = await open_graph_editor(studio_user, studio, nodes=[_ADD] * 4, prepare=_two_pairs)
    a, _, c, _ = opened.nodes
    before = {n: _at(opened, n) for n in opened.nodes}
    menu = await _menu(studio_user, a, c)

    _click(studio_user, _row(menu, hui.icon.layout, hui.icon.arrange_flow))

    assert await eventually(lambda: _selected(opened)[0] == set(opened.nodes))
    assert opened.entry.editor.undo()
    assert {n: _at(opened, n) for n in opened.nodes} == before


async def test_an_arrange_with_nothing_to_move_keeps_the_selection_and_says_so(studio_user, studio):
    """Every node is locked, so an arrange that went on would select none of them."""
    opened, ids = await _opened(studio_user, studio, locked="abc")
    browser_sends(
        studio_user, SelectionChangedEvent(selectedNodes=[ids["a"]], selectedEdges=[], activeNodeId=ids["a"])
    )

    (row,) = await _arrange_all(studio_user)
    _click(studio_user, row)

    assert await eventually(lambda: bool(studio_user.notify.messages))
    assert _selected(opened) == ({ids["a"]}, set())


def _quadrant(opened: OpenGraph, node: str, of: str) -> tuple[bool, bool]:
    """Whether ``node`` is to the right of ``of``, and whether it is below it (canvas y points down)."""
    (x, y), (ox, oy) = _at(opened, node), _at(opened, of)
    return x > ox, y > oy


_TURNS = [
    (hui.icon.rotate_clockwise, (False, True)),
    (hui.icon.rotate_counter_clockwise, (True, False)),
]


@pytest.mark.parametrize(("icon", "turned"), _TURNS)
async def test_a_rotate_row_turns_the_selection_a_quarter_and_keeps_menu_and_selection(
    studio_user, studio, icon, turned
):
    """Node b starts right of and below a: clockwise takes it left and below, counter right and above."""
    opened, ids = await _opened(studio_user, studio)
    a, b = ids["a"], ids["b"]
    menu = await _menu(studio_user, a, b)
    assert _quadrant(opened, b, a) == (True, True)

    _click(studio_user, _row(menu, hui.icon.layout, icon))

    assert await eventually(lambda: _quadrant(opened, b, a) == turned)
    assert _open_popups(studio_user) == [menu], "the next turn is one more click"
    assert _selected(opened) == ({a, b}, set())


@pytest.mark.parametrize("icon", [hui.icon.arrange_flow, hui.icon.rotate_clockwise])
async def test_the_stage_declines_to_lay_out_and_says_so(studio_user, studio, icon):
    opened, ids = await _opened(studio_user, studio, stage=True)
    assert _view_on_screen(studio_user) == "stage"
    before = _everywhere(opened)
    menu = await _menu(studio_user, ids["a"], ids["b"])

    _click(studio_user, _row(menu, hui.icon.layout, icon))

    assert await eventually(lambda: bool(studio_user.notify.messages))
    assert _everywhere(opened) == before


# ---------------------------------------------------------------------------
# Select
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("icon", "start", "locked", "selects"),
    [
        (hui.icon.select_downstream, "a", "", "bc"),
        (hui.icon.select_upstream, "c", "", "ab"),
        (hui.icon.select_downstream, "a", "c", "b"),
    ],
    ids=["downstream", "upstream", "a-locked-node-left-out"],
)
async def test_a_select_row_selects_the_nodes_on_its_side_instead(
    studio_user, studio, icon, start, locked, selects
):
    opened, ids = await _opened(studio_user, studio, locked=locked)
    menu = await _menu(studio_user, ids[start])

    _click(studio_user, _row(menu, hui.icon.select_flow, icon))

    assert await eventually(lambda: _selected(opened) == ({ids[n] for n in selects}, set()))


async def test_select_on_the_stage_keeps_to_the_nodes_on_it(studio_user, studio):
    opened, ids = await _opened(studio_user, studio, off_stage="b", stage=True)
    menu = await _menu(studio_user, ids["c"])

    _click(studio_user, _row(menu, hui.icon.select_flow, hui.icon.select_upstream))

    assert await eventually(lambda: _selected(opened) == ({ids["a"]}, set()))


# ---------------------------------------------------------------------------
# the selection toolbar's ⋯, and Arrange All
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("submenu", "icon", "start", "selects"),
    [
        (hui.icon.layout, hui.icon.arrange_downstream, "b", "bc"),
        (hui.icon.select_flow, hui.icon.select_upstream, "c", "ab"),
    ],
    ids=["arrange", "select"],
)
async def test_the_toolbar_offers_the_same_verbs(studio_user, studio, submenu, icon, start, selects):
    opened, ids = await _opened(studio_user, studio)
    toolbar = await _toolbar(studio_user, ids[start])

    _click(studio_user, _row(toolbar, submenu, icon))

    assert await eventually(lambda: _selected(opened)[0] == {ids[n] for n in selects})


async def test_the_toolbar_rotates_the_selection(studio_user, studio):
    opened, ids = await _opened(studio_user, studio)
    a, b = ids["a"], ids["b"]
    toolbar = await _toolbar(studio_user, a, b)

    _click(studio_user, _row(toolbar, hui.icon.layout, hui.icon.rotate_clockwise))

    assert await eventually(lambda: _quadrant(opened, b, a) == (False, True))


async def _arrange_all(user: Any) -> list[Any]:
    """Right-click the canvas; return the Arrange All row in the "…" of the menu that opens, if any."""
    browser_sends(user, ContextMenuCanvasEvent(**_AT))
    assert await eventually(lambda: len(_open_popups(user)) == 1)
    (menu,) = _open_popups(user)
    return _rows(menu, hui.icon.arrange_all)


async def test_arrange_all_lays_out_every_unlocked_node_as_one_step(studio_user, studio):
    opened, ids = await _opened(studio_user, studio, locked="a")
    before = {n: _at(opened, n) for n in opened.nodes}

    (row,) = await _arrange_all(studio_user)
    _click(studio_user, row)

    assert await eventually(lambda: _at(opened, ids["c"]) != before[ids["c"]])
    assert _at(opened, ids["a"]) == before[ids["a"]]
    assert opened.entry.editor.undo()
    assert {n: _at(opened, n) for n in opened.nodes} == before


async def test_one_node_is_not_offered_arrange_all(studio_user, studio):
    await open_graph_editor(studio_user, studio, nodes=[_ADD])

    assert await _arrange_all(studio_user) == []
