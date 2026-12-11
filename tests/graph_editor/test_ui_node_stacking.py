"""A card carries its node's stacking order as its z-index, restyled with no redraw, and a stage canvas
never magnifies a card on hover.

A real graph editor (``tests/graph_editor/real_editor.py``) draws the cards; a test reads the style
and the props of the elements on the page. The stacking order is written to the node's settings, as
the Arrange rows do (``test_arrange_submenu.py`` clicks those), and a node is rebuilt from the
selection menu's Rebuild ▸ Reset, which the browser right-clicks.

A hot reload rebuilds the node too, through the same refresh of its card, which reads no reason; how
the rebuilt node keeps its data is core's (``tests/core/test_node/test_reload_previous_setup.py``).
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from nicegui.testing.user_interaction import UserInteraction

from haywire.api.workbench import hui
from haywire.ui.components.graph.event_definitions import ContextMenuSelectedEvent, SelectionChangedEvent
from haywire.ui.components.zoom.settings import EditorPanZoomSettings
from tests.graph_editor.real_editor import (
    OpenGraph,
    browser_sends,
    canvas_of,
    canvases_of,
    open_graph_editor,
)
from tests.graph_editor.test_canvas_event_gating import _open_popups
from tests.graph_editor.test_graph_editor_views import _on_stage, _show, _view, _view_on_screen
from tests.graph_editor.test_selection_toolbar_provider import _rows, _submenu
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_ADD = "haybale-testing:node:AddFloatProbeNode"
_AT: dict[str, Any] = {"screenX": 1, "screenY": 2, "canvasX": 3, "canvasY": 4}
_FIELD = {"patch": "z", "stage": "stage_z"}  # the stacking order each view's cards read


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


async def _opened(user: Any, studio: Any, view: str) -> OpenGraph:
    """An editor on one node, on the stage too, showing ``view``; its card is on the canvas."""
    opened = await open_graph_editor(user, studio, nodes=[_ADD], prepare=_on_stage(0, open_view=view))
    opened.entry.graph.force_validation()  # the studio's tick has run since the graph was made
    assert _view_on_screen(user) == view
    assert await eventually(lambda: _card(user, opened) is not None), "the canvas has mounted the card"
    return opened


def _card(user: Any, opened: OpenGraph, canvas: Any = None) -> Any:
    """The element holding the node's card on ``canvas`` (the one on screen if not given), if drawn."""
    within = canvas if canvas is not None else canvas_of(user)
    node = opened.nodes[0]
    return next((el for el in within.descendants() if el.props.get("data-node-id") == node), None)


def _z(user: Any, opened: OpenGraph) -> str | None:
    """The z-index of the node's card on the canvas on screen."""
    return _card(user, opened).style.get("z-index")


def _props(opened: OpenGraph) -> Any:
    return opened.entry.graph.get_node_wrapper(opened.nodes[0]).node.props


async def test_a_card_restyles_to_its_nodes_stacking_order_without_a_redraw(studio_user, studio):
    """Only the z-index changes: a redrawn card would lose its widgets' state and flicker."""
    opened = await _opened(studio_user, studio, "patch")
    assert _z(studio_user, opened) == "0"
    drawn = [el.id for el in _card(studio_user, opened).descendants()]

    _props(opened).z = 7

    assert _z(studio_user, opened) == "7"
    assert [el.id for el in _card(studio_user, opened).descendants()] == drawn


async def test_a_stage_card_reads_the_stage_order(studio_user, studio):
    opened = await _opened(studio_user, studio, "stage")

    _props(opened).z = 9
    _props(opened).stage_z = 3

    assert _z(studio_user, opened) == "3"


async def _reset(user: Any, opened: OpenGraph) -> None:
    """Right-click the node and click Reset in the Rebuild submenu of the menu that opens."""
    node = opened.nodes[0]
    browser_sends(user, SelectionChangedEvent(selectedNodes=[node], selectedEdges=[], activeNodeId=node))
    browser_sends(user, ContextMenuSelectedEvent(**_AT, selectedNodes=[node], selectedEdges=[]))
    assert await eventually(lambda: len(_open_popups(user)) == 1)
    (menu,) = _open_popups(user)
    (row,) = _rows(_submenu(menu, hui.icon.refresh), hui.icon.reset)
    UserInteraction(user, {row}, None).click()


@pytest.mark.parametrize("view", ["patch", "stage"])
async def test_the_card_follows_the_rebuilt_node_and_not_the_old_one(studio_user, studio, view):
    opened = await _opened(studio_user, studio, view)
    field = _FIELD[view]
    wrapper = opened.entry.graph.get_node_wrapper(opened.nodes[0])
    setattr(wrapper.node.props, field, 7)
    old = wrapper.node

    await _reset(studio_user, opened)
    assert await eventually(lambda: opened.entry.graph.force_validation() or wrapper.node is not old)

    assert _z(studio_user, opened) == "7", "the rebuilt node keeps its order, and the card shows it"
    setattr(old.props, field, 11)
    assert _z(studio_user, opened) == "7", "the old node no longer restyles the card"
    setattr(wrapper.node.props, field, 4)
    assert _z(studio_user, opened) == "4"


@pytest.fixture
def hover_scale() -> Iterator[EditorPanZoomSettings]:
    """The studio's hover-magnifier settings, put back after the test."""
    settings = EditorPanZoomSettings()
    before = settings.hover_scale_enabled
    yield settings
    settings.hover_scale_enabled = before


async def test_a_stage_canvas_never_magnifies_on_hover(studio_user, studio, hover_scale):
    opened = await _opened(studio_user, studio, "patch")
    _show(studio_user, "stage")
    assert await eventually(lambda: _view_on_screen(studio_user) == "stage")
    canvases = {_view(canvas): canvas for canvas in canvases_of(studio_user, opened)}
    assert set(canvases) == {"patch", "stage"}
    hover_scale.hover_scale_enabled = False

    hover_scale.hover_scale_enabled = True

    assert canvases["patch"].props["hover-scale-enabled"] is True
    assert canvases["stage"].props["hover-scale-enabled"] is False
