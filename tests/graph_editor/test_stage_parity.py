"""The stage view edits like the patch view: gestures, the lock, menus, the selection toolbar and commands.

A real graph editor (``tests/graph_editor/real_editor.py``) opens on its stage canvas; each event
comes from the browser as the canvas's Vue component emits it. A test reads the graph, the
session, the menus open on the page or what the server sent the browser back.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from nicegui import ui
from nicegui.testing.user_interaction import UserInteraction

from haybale_graph_editor.editors.graph_canvas.handlers.selection import DUPLICATE_OFFSET
from haybale_graph_editor.states.edit_state import EditState
from haywire.api.workbench import hui
from haywire.core.access import AccessTier, access_provider, set_access_provider
from haywire.core.node.layout import PATCH, STAGE
from haywire.core.signals import Cut, Duplicate, ToggleLock
from haywire.ui.components.graph.event_definitions import (
    ContextMenuCanvasEvent,
    ContextMenuEdgeEvent,
    ContextMenuSelectedEvent,
    RemoveFromStageEvent,
    SelectionChangedEvent,
    UserDragEndEvent,
    UserDragStartEvent,
    UserDragUpdateEvent,
    UserRemoveEvent,
)
from haywire.ui.components.popup.popup import Popup
from tests.access_stubs import TierStub
from tests.graph_editor.real_editor import (
    OpenGraph,
    browser_sends,
    canvas_of,
    open_graph_editor,
    record_browser,
)
from tests.graph_editor.test_canvas_event_gating import _open_popups, _select_and_report_bounds
from tests.graph_editor.test_graph_editor_views import _on_stage, _show, _view_on_screen
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_PRINT = "haybale-testing:node:PrintProbeNode"
_ANNOTATION = "haywire-core:node:AnnotationNode"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def tier() -> Iterator[Any]:
    """Set the principal's tier for the rest of the test: ``tier(AccessTier.VIEW)``; restored after."""
    previous = access_provider()
    yield lambda t: set_access_provider(TierStub(lambda _name: t))
    set_access_provider(previous)


async def _stage(user: Any, studio: Any, *on_stage: int) -> OpenGraph:
    """An editor on its stage canvas over two nodes; those at ``on_stage`` (both by default) are on it."""
    opened = await open_graph_editor(
        user, studio, nodes=[_PRINT, _PRINT], prepare=_on_stage(*(on_stage or (0, 1)), open_view="stage")
    )
    assert _view_on_screen(user) == "stage"
    _ticked(opened)  # the studio's tick has run since the graph was made
    staged = [opened.nodes[i] for i in on_stage or (0, 1)]
    assert await eventually(lambda: _cards(user) == set(staged)), "the canvas has mounted its cards"
    return opened


def _cards(user: Any) -> set[str]:
    """The ids of the nodes whose card the canvas on screen shows."""
    return {el.props["data-node-id"] for el in canvas_of(user).descendants() if "data-node-id" in el.props}


def _props(opened: OpenGraph, node: str) -> Any:
    return opened.entry.graph.get_node_wrapper(node).node.props


def _selected(opened: OpenGraph) -> set[str]:
    return set(opened.session.context.data[EditState].selected_nodes)


def _select(user: Any, *nodes: str) -> None:
    browser_sends(
        user, SelectionChangedEvent(selectedNodes=list(nodes), selectedEdges=[], activeNodeId=nodes[0])
    )


def _ticked(opened: OpenGraph) -> bool:
    """Run the graph's validation, as the studio's tick does; a canvas follows what it reports."""
    opened.entry.graph.force_validation()
    return True


def _send(user: Any, opened: OpenGraph, *commands: type) -> None:
    with user:
        for command in commands:
            opened.session.publish(command(binding_id=opened.wrapper.editor_binding_id))


# ---------------------------------------------------------------------------
# gestures
# ---------------------------------------------------------------------------


async def test_a_drag_on_the_stage_moves_the_card_on_the_stage_only(studio_user, studio):
    opened = await _stage(studio_user, studio)
    node = opened.nodes[0]
    patch_before = _props(opened, node).get_position(PATCH)

    browser_sends(studio_user, UserDragStartEvent(nodes=[node]))
    browser_sends(studio_user, UserDragUpdateEvent(positions={node: {"x": 900.0, "y": 700.0}}))
    browser_sends(studio_user, UserDragEndEvent(nodes=[node]))

    assert await eventually(
        lambda: STAGE.to_canvas(*_props(opened, node).get_position(STAGE)) == (900.0, 700.0)
    )
    assert _props(opened, node).get_position(PATCH) == patch_before


async def test_a_removal_on_the_stage_deletes_the_node_in_one_undo_step(studio_user, studio):
    opened = await _stage(studio_user, studio)
    node = opened.nodes[0]

    browser_sends(studio_user, UserRemoveEvent(nodes=[node], edges=[]))
    assert await eventually(lambda: opened.entry.graph.get_node_wrapper(node) is None)

    assert opened.entry.editor.undo()
    assert opened.entry.graph.get_node_wrapper(node) is not None


async def test_taking_a_node_off_the_stage_takes_it_out_of_the_stage_selection(studio_user, studio):
    opened = await _stage(studio_user, studio)
    node, other = opened.nodes
    _select(studio_user, node, other)
    assert await eventually(lambda: _selected(opened) == {node, other})

    browser_sends(studio_user, RemoveFromStageEvent(node_ids=[node]))
    assert await eventually(lambda: _props(opened, node).on_stage is False)

    assert await eventually(lambda: _ticked(opened) and _cards(studio_user) == {other})
    assert _selected(opened) == {other}


# ---------------------------------------------------------------------------
# below edit: the tier and the lock
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("below", [AccessTier.VIEW, AccessTier.OPERATE])
async def test_below_edit_the_stage_refuses_a_removal_and_takes_a_selection(
    studio_user, studio, tier, below
):
    tier(below)
    opened = await _stage(studio_user, studio)
    node = opened.nodes[0]

    browser_sends(studio_user, UserRemoveEvent(nodes=[node], edges=[]))
    _select(studio_user, node)

    assert await eventually(lambda: _selected(opened) == {node}), "selecting is looking"
    assert opened.entry.graph.get_node_wrapper(node) is not None


async def test_a_locked_stage_refuses_a_removal(studio_user, studio):
    opened = await _stage(studio_user, studio)
    node = opened.nodes[0]
    _send(studio_user, opened, ToggleLock)

    browser_sends(studio_user, UserRemoveEvent(nodes=[node], edges=[]))
    _select(studio_user, node)

    assert await eventually(lambda: _selected(opened) == {node})
    assert opened.entry.graph.get_node_wrapper(node) is not None


async def test_a_refused_stage_drag_puts_the_card_back_where_it_sits_on_the_stage(studio_user, studio, tier):
    """The browser already moved the card; the server sends it back to its stage spot, not its patch one."""
    tier(AccessTier.OPERATE)
    opened = await _stage(studio_user, studio)
    node = opened.nodes[0]
    sent = record_browser(studio_user)

    browser_sends(studio_user, UserDragEndEvent(nodes=[node]))

    assert await eventually(lambda: bool(sent.of_type("syncNodePosition")))
    x, y = STAGE.to_canvas(*_props(opened, node).get_position(STAGE))
    assert sent.of_type("syncNodePosition") == [{"nodeId": node, "position": {"x": x, "y": y}}]


# ---------------------------------------------------------------------------
# menus and the selection toolbar
# ---------------------------------------------------------------------------

_AT: dict[str, Any] = {"screenX": 1, "screenY": 2, "canvasX": 3, "canvasY": 4}


def _linked(entry: Any) -> None:
    """Put both annotations on the stage, linked as the stage shows a link."""
    _on_stage(0, 1, open_view="stage")(entry)
    first, second = entry.graph.node_wrappers
    assert entry.editor.create_edge(first, "bottom_0", second, "top_0")


def _menus(opened: OpenGraph) -> dict[str, Any]:
    (edge,) = opened.entry.graph.edge_wrappers
    return {
        "background": ContextMenuCanvasEvent(**_AT),
        "edge": ContextMenuEdgeEvent(**_AT, edge_id=edge),
        "selection": ContextMenuSelectedEvent(**_AT, selectedNodes=[opened.nodes[0]], selectedEdges=[]),
    }


@pytest.mark.parametrize("menu", ["background", "edge", "selection"])
async def test_a_context_menu_opens_on_the_stage(studio_user, studio, menu):
    opened = await open_graph_editor(studio_user, studio, nodes=[_ANNOTATION, _ANNOTATION], prepare=_linked)
    assert _view_on_screen(studio_user) == "stage"

    browser_sends(studio_user, _menus(opened)[menu])

    assert await eventually(lambda: len(_open_popups(studio_user)) == 1)


def _stage_rows(popup: Popup) -> dict[str, Any]:
    """The rows in ``popup`` that put the selection on the stage or take it off, by their icon."""
    rows: dict[str, Any] = {}
    for icon in popup.descendants():
        if isinstance(icon, ui.icon) and icon.props.get("name") in (
            hui.icon.stage_add,
            hui.icon.stage_remove,
        ):
            assert icon.parent_slot is not None
            row = icon.parent_slot.parent
            rows["add" if icon.props["name"] == hui.icon.stage_add else "remove"] = row
    return rows


async def _selection_menu(user: Any, opened: OpenGraph, *nodes: str) -> dict[str, Any]:
    """Right-click the selection ``nodes``; return the stage rows of the menu that opens."""
    _select(user, *nodes)
    browser_sends(user, ContextMenuSelectedEvent(**_AT, selectedNodes=list(nodes), selectedEdges=[]))
    assert await eventually(lambda: len(_open_popups(user)) == 1)
    (menu,) = _open_popups(user)
    return _stage_rows(menu)


async def test_the_stage_selection_menu_takes_a_node_off_the_stage(studio_user, studio):
    opened = await _stage(studio_user, studio)
    node = opened.nodes[0]

    rows = await _selection_menu(studio_user, opened, node)
    assert set(rows) == {"remove"}, "an on-stage selection has nothing to add"
    UserInteraction(studio_user, {rows["remove"]}, None).click()

    assert await eventually(lambda: _props(opened, node).on_stage is False)


async def test_the_patch_selection_menu_puts_a_node_on_the_stage(studio_user, studio):
    opened = await open_graph_editor(studio_user, studio, nodes=[_PRINT])
    node = opened.nodes[0]

    rows = await _selection_menu(studio_user, opened, node)
    assert set(rows) == {"add"}, "an off-stage selection has nothing to remove"
    UserInteraction(studio_user, {rows["add"]}, None).click()

    assert await eventually(lambda: _props(opened, node).on_stage is True)


async def test_a_selection_half_on_the_stage_is_offered_both_rows(studio_user, studio):
    opened = await open_graph_editor(studio_user, studio, nodes=[_PRINT, _PRINT], prepare=_on_stage(0))

    assert set(await _selection_menu(studio_user, opened, *opened.nodes)) == {"add", "remove"}


def _icons(popup: Popup) -> set[str]:
    """What the toolbar shows: the icon of each of its buttons and rows."""
    return {
        str(el.props.get("icon") or el.props.get("name"))
        for el in popup.descendants()
        if isinstance(el, ui.button | ui.icon) and (el.props.get("icon") or el.props.get("name"))
    }


async def _toolbar(user: Any, node: str) -> Popup:
    await _select_and_report_bounds(user, node)
    assert await eventually(lambda: len(_open_popups(user)) == 1)
    (toolbar,) = _open_popups(user)
    return toolbar


async def test_the_selection_toolbar_on_the_stage_offers_what_it_offers_in_the_patch(studio_user, studio):
    opened = await _stage(studio_user, studio)
    node = opened.nodes[0]
    on_stage = _icons(await _toolbar(studio_user, node))

    _show(studio_user, "patch")
    assert await eventually(lambda: _view_on_screen(studio_user) == "patch")
    in_patch = _icons(await _toolbar(studio_user, node))

    assert on_stage
    assert on_stage == in_patch


@pytest.mark.parametrize(("row", "on_stage"), [("remove", False), ("add", True)])
async def test_the_selection_toolbar_moves_a_node_on_or_off_the_stage(studio_user, studio, row, on_stage):
    if on_stage:
        opened = await open_graph_editor(studio_user, studio, nodes=[_PRINT])
    else:
        opened = await _stage(studio_user, studio)
    node = opened.nodes[0]

    rows = _stage_rows(await _toolbar(studio_user, node))
    UserInteraction(studio_user, {rows[row]}, None).click()

    assert await eventually(lambda: _props(opened, node).on_stage is on_stage)


# ---------------------------------------------------------------------------
# commands
# ---------------------------------------------------------------------------


async def test_duplicate_on_the_stage_puts_the_copy_beside_the_original_on_the_stage(studio_user, studio):
    opened = await _stage(studio_user, studio, 0)
    original = opened.nodes[0]
    x, y = _props(opened, original).get_position(STAGE)

    _select(studio_user, original)
    _send(studio_user, opened, Duplicate)

    assert await eventually(lambda: len(opened.entry.graph.node_wrappers) == 3)
    (copy,) = set(opened.entry.graph.node_wrappers) - set(opened.nodes)
    assert _props(opened, copy).on_stage is True
    assert _props(opened, copy).get_position(STAGE) == (x + DUPLICATE_OFFSET, y + DUPLICATE_OFFSET)


async def test_cut_on_the_stage_takes_the_selection(studio_user, studio):
    opened = await _stage(studio_user, studio, 0)
    on_stage, off_stage = opened.nodes
    _select(studio_user, on_stage)

    _send(studio_user, opened, Cut)

    assert await eventually(lambda: opened.entry.graph.get_node_wrapper(on_stage) is None)
    assert opened.entry.graph.get_node_wrapper(off_stage) is not None
