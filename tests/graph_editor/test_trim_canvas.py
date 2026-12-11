"""Trim Canvas, the icon on the canvas menu's toolbar: centre the nodes on a canvas trimmed to them.

A real graph editor (``tests/graph_editor/real_editor.py``) opens on two nodes far from the
canvas's corner. The right-click comes from the browser as the canvas's Vue component sends it;
a test clicks the toolbar's Trim icon, found by its icon, and reads where the nodes went, the
undo history, and when the server asks the browser to fit the view.
"""

from __future__ import annotations

from typing import Any

import pytest

from haywire.api.workbench import hui
from haywire.core.node.layout import PATCH, STAGE
from haywire.ui.components.graph.event_definitions import ContextMenuCanvasEvent
from tests.graph_editor.real_editor import (
    BrowserLog,
    OpenGraph,
    browser_sends,
    open_graph_editor,
    record_browser,
)
from tests.graph_editor.test_canvas_event_gating import _open_popups
from tests.graph_editor.test_graph_editor_views import _on_stage
from tests.graph_editor.test_selection_toolbar_provider import _buttons, _click, _icon_of
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_ADD = "haybale-testing:node:AddFloatProbeNode"
_AT: dict[str, Any] = {"screenX": 1, "screenY": 2, "canvasX": 3, "canvasY": 4}
_FAR = [(3000.0, 2500.0), (3400.0, 2700.0)]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _far(*, stage: bool = False) -> Any:
    """A ``prepare`` putting the nodes far from the corner, in the patch and on the stage."""

    def prepare(entry: Any) -> None:
        wrappers = list(entry.graph.node_wrappers.values())
        for wrapper, (x, y) in zip(wrappers, _FAR[: len(wrappers)], strict=True):
            props = wrapper.node.props
            props.posX, props.posY = x, y
            props.stage_x, props.stage_y = x, y
        if stage:
            _on_stage(0, 1, open_view="stage")(entry)
        entry.editor.history_manager.clear()

    return prepare


async def _opened(user: Any, studio: Any, *, count: int = 2, stage: bool = False) -> OpenGraph:
    opened = await open_graph_editor(user, studio, nodes=[_ADD] * count, prepare=_far(stage=stage))
    opened.entry.graph.force_validation()  # the studio's tick has run since the graph was made
    return opened


def _at(opened: OpenGraph, node: str, channel: Any = PATCH) -> tuple[float, float]:
    return opened.entry.graph.get_node_wrapper(node).node.props.get_position(channel)


def _everywhere(opened: OpenGraph) -> dict[str, Any]:
    return {n: (_at(opened, n), _at(opened, n, STAGE)) for n in opened.nodes}


async def _toolbar_icons(user: Any) -> list[str]:
    """Right-click the canvas; return the icons of the menu's toolbar buttons, in order."""
    browser_sends(user, ContextMenuCanvasEvent(**_AT))
    assert await eventually(lambda: len(_open_popups(user)) == 1)
    (menu,) = _open_popups(user)
    return [str(_icon_of(el)) for el in menu.descendants() if el.props.get("icon") is not None]


async def _trim(user: Any) -> None:
    """Right-click the canvas and click Trim in the menu that opens."""
    browser_sends(user, ContextMenuCanvasEvent(**_AT))
    assert await eventually(lambda: len(_open_popups(user)) == 1)
    (menu,) = _open_popups(user)
    assert hui.icon.trim_canvas in _buttons(menu)
    (button,) = [el for el in menu.descendants() if _icon_of(el) == hui.icon.trim_canvas]
    _click(user, button)


def _fits(log: BrowserLog) -> int:
    """How many times the server asked the browser to fit the view to the cards."""
    return sum(1 for _el, method, _args in log.calls if method == "fitToContent")


@pytest.mark.parametrize(("count", "offered"), [(0, False), (1, True)], ids=["empty", "one-node"])
async def test_trim_is_offered_next_to_focus_once_the_graph_has_a_node(studio_user, studio, count, offered):
    await _opened(studio_user, studio, count=count)

    icons = await _toolbar_icons(studio_user)

    assert (hui.icon.trim_canvas in icons) is offered
    if offered:
        assert icons[icons.index(hui.icon.focus_graph) + 1] == hui.icon.trim_canvas


async def test_trim_centres_the_nodes_on_a_trimmed_canvas_as_one_step(studio_user, studio):
    opened = await _opened(studio_user, studio)
    a, b = opened.nodes
    before = _everywhere(opened)

    await _trim(studio_user)

    assert await eventually(lambda: _at(opened, a) != before[a][0])
    assert _at(opened, a)[0] < before[a][0][0], "toward the corner"
    (ax, ay), (bx, by) = _at(opened, a), _at(opened, b)
    assert (bx - ax, by - ay) == (400.0, 200.0), "the nodes move together"
    assert opened.entry.graph.trimmed_positions(PATCH) == {}, "a second trim has nothing to move"
    assert {n: s for n, (_p, s) in _everywhere(opened).items()} == {n: s for n, (_p, s) in before.items()}

    assert opened.entry.editor.undo()
    assert _everywhere(opened) == before
    assert not opened.entry.editor.can_undo()


async def test_the_view_fits_once_the_moved_cards_are_drawn(studio_user, studio):
    """The fit waits for the validation that moves and resizes the cards, so it fits where they end."""
    opened = await _opened(studio_user, studio)
    log = record_browser(studio_user)

    await _trim(studio_user)
    assert _fits(log) == 0, "not before the cards have moved"

    assert await eventually(lambda: _fits(log) == 1)
    a, b = opened.nodes
    sent = len(log.events)
    assert opened.entry.editor.create_edge(a, "result", b, "value_a")
    assert await eventually(lambda: len(log.events) > sent), "the edge's validation reached the canvas"
    assert _fits(log) == 1, "a later validation fits nothing more"


async def test_a_trimmed_canvas_only_fits_the_view(studio_user, studio):
    opened = await _opened(studio_user, studio)
    first = record_browser(studio_user)
    await _trim(studio_user)
    assert await eventually(lambda: _fits(first) == 1), "the first trim's fit is done"
    trimmed, steps = _everywhere(opened), opened.entry.editor.history_manager.undo_redo_count
    log = record_browser(studio_user)

    await _trim(studio_user)

    assert await eventually(lambda: _fits(log) == 1)
    assert _everywhere(opened) == trimmed
    assert opened.entry.editor.history_manager.undo_redo_count == steps


async def test_the_stage_declines_to_trim(studio_user, studio):
    opened = await _opened(studio_user, studio, stage=True)
    before = _everywhere(opened)
    log = record_browser(studio_user)

    await _trim(studio_user)

    assert await eventually(lambda: bool(studio_user.notify.messages)), "the user is told why"
    await eventually(lambda: _fits(log) > 0, timeout_s=0.5)
    assert _fits(log) == 0
    assert _everywhere(opened) == before
    assert not opened.entry.editor.can_undo()
