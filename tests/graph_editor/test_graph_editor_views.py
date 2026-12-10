"""Each level of the graph editor has two views, the patch and the stage, switched in its header.

A real editor over a real haystack graph (``tests/graph_editor/real_editor.py``). A node is on
the stage when its ``on_stage`` is set. A view's canvas is built the first time it is shown and
kept after: switching back shows the same canvas, where it looked and with what it selected,
and the lock of a level reaches both. A test reads what the user sees (which canvas is on
screen, the pressed button of the switch, what the browser was told to do) and what the
session's panels read (``EditState``).
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from nicegui import ui
from nicegui.testing.user_interaction import UserInteraction

from haybale_graph_editor.signals import ActiveNodeRedrawn
from haybale_graph_editor.states.edit_state import EditState
from haywire.core.access import AccessTier, LevelMode, access_provider, set_access_provider
from haywire.core.graph.types import ChangeReason
from haywire.core.node.layout import STAGE
from haywire.core.signals import Delete, GraphDataMutated, ToggleLock, ToggleStageView
from haywire.ui.components.graph.event_definitions import SelectionBoundsEvent, SelectionChangedEvent
from haywire.ui.components.popup.popup import Popup
from haywire.ui.components.zoom.pan import ZoomPanContainer
from tests.access_stubs import TierStub
from tests.graph_editor.real_editor import (
    OpenGraph,
    _shown,
    browser_sends,
    canvas_of,
    canvases_of,
    open_graph_editor,
    open_graph_tabs,
    open_side_by_side,
    record_browser,
)
from tests.graph_editor.test_graph_editor_placement_levels import (
    _accept,
    _blur_with_another_node,
    _confirm,
    _in_blur,
    _undo,
)
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_PRINT = "haybale-testing:node:PrintProbeNode"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def tier() -> Iterator[Any]:
    """Set the principal's tier for the rest of the test: ``tier(AccessTier.VIEW)``; restored after."""
    previous = access_provider()
    yield lambda t: set_access_provider(TierStub(lambda _name: t))
    set_access_provider(previous)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _on_stage(*nodes: int, open_view: str | None = None) -> Any:
    """A ``prepare`` putting the nodes at ``nodes`` (indexes) on the stage, and setting ``open_view``."""

    def prepare(entry: Any) -> None:
        wrappers = list(entry.graph.node_wrappers.values())
        for i in nodes:
            wrappers[i].node.props.on_stage = True
        if open_view is not None:
            entry.graph.props.open_view = open_view

    return prepare


def _view(canvas: Any) -> str:
    """Which view ``canvas`` draws, as the page marks a stage canvas."""
    return "stage" if canvas.props.get("data-hw-stage") else "patch"


def _view_on_screen(user: Any, opened: OpenGraph | None = None) -> str:
    return _view(canvas_of(user, opened))


def _switch(user: Any, opened: OpenGraph | None = None) -> dict[str, Any]:
    """The buttons of the Patch | Stage switch on screen, by view; the patch's comes first."""
    buttons = [
        el
        for el in user.client.elements.values()
        if isinstance(el, ui.button) and "aria-pressed" in el.props and _shown(el)
    ]
    if opened is not None:
        inside = {id(el) for el in opened.panel.descendants()}
        buttons = [b for b in buttons if id(b) in inside]
    patch, stage = buttons
    return {"patch": patch, "stage": stage}


def _pressed(user: Any, opened: OpenGraph | None = None) -> list[str]:
    """The views whose button the switch shows pressed."""
    return [view for view, button in _switch(user, opened).items() if button.props["aria-pressed"] == "true"]


def _show(user: Any, view: str, opened: OpenGraph | None = None) -> None:
    """Click ``view``'s button in the switch."""
    UserInteraction(user, {_switch(user, opened)[view]}, None).click()


def _select(user: Any, *nodes: str, active: str, opened: OpenGraph | None = None) -> None:
    """Select ``nodes`` on the canvas on screen (``opened``'s), ``active`` the one clicked last."""
    event = SelectionChangedEvent(selectedNodes=list(nodes), selectedEdges=[], activeNodeId=active)
    browser_sends(user, event, opened)


def _edit_state(opened: OpenGraph) -> Any:
    return opened.session.context.data[EditState]


def _listen(opened: OpenGraph, signal_type: type) -> list[Any]:
    heard: list[Any] = []
    opened.session.subscribe(signal_type, heard.append)
    return heard


def _send(user: Any, opened: OpenGraph, command: type) -> None:
    with user:
        opened.session.publish(command(binding_id=opened.wrapper.editor_binding_id))


def _zoom_of(canvas: Any) -> ZoomPanContainer:
    """The zoom-and-pan container ``canvas`` sits in."""
    element = canvas
    while not isinstance(element, ZoomPanContainer):
        element = element.parent_slot.parent
    return element


def _browser_reports_viewport(user: Any, canvas: Any, zoom: float, pan_x: float, pan_y: float) -> None:
    """Report where ``canvas`` looks, as the browser does after each settled gesture (and once mounted)."""
    args = {"zoom": zoom, "panX": pan_x, "panY": pan_y, "width": 800, "height": 600}
    UserInteraction(user, {_zoom_of(canvas)}, None).trigger("transformChanged", args)


def _zoom_moves(log: Any, canvas: Any) -> list[tuple[str, list[Any]]]:
    """What the server told ``canvas``'s zoom container to do, as the browser received it."""
    return log.methods_run_on(_zoom_of(canvas))


def _open_toolbars(user: Any) -> int:
    return len([p for p in user.client.elements.values() if isinstance(p, Popup) and p.is_open])


# ---------------------------------------------------------------------------
# the switch
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("open_view", ["patch", "stage"])
async def test_a_graph_opens_on_its_open_view(studio_user, studio, open_view) -> None:
    await open_graph_editor(studio_user, studio, prepare=_on_stage(open_view=open_view))

    assert _view_on_screen(studio_user) == open_view
    assert _pressed(studio_user) == [open_view]


async def test_clicking_a_view_shows_it_and_presses_its_button(studio_user, studio) -> None:
    await open_graph_editor(studio_user, studio)

    _show(studio_user, "stage")
    assert (_view_on_screen(studio_user), _pressed(studio_user)) == ("stage", ["stage"])

    _show(studio_user, "patch")
    assert (_view_on_screen(studio_user), _pressed(studio_user)) == ("patch", ["patch"])


async def test_a_view_is_built_once_and_shown_again_after(studio_user, studio) -> None:
    """The same canvas, so a view keeps where it looked and what it selected."""
    opened = await open_graph_editor(studio_user, studio)
    patch = canvas_of(studio_user)
    _show(studio_user, "stage")
    stage = canvas_of(studio_user)

    _show(studio_user, "patch")
    assert canvas_of(studio_user) is patch
    _show(studio_user, "stage")
    assert canvas_of(studio_user) is stage
    assert canvases_of(studio_user, opened) == [patch, stage]


async def test_clicking_the_view_on_screen_builds_nothing(studio_user, studio) -> None:
    opened = await open_graph_editor(studio_user, studio)
    patch = canvas_of(studio_user)

    _show(studio_user, "patch")

    assert canvases_of(studio_user, opened) == [patch]
    assert _pressed(studio_user) == ["patch"]


async def test_the_toggle_switches_the_view_even_locked_and_at_view_tier(studio_user, studio, tier) -> None:
    """Switching views is looking: it needs no edit, and the lock does not hold it."""
    opened = await open_graph_editor(
        studio_user, studio, prepare=lambda e: setattr(e.graph.props, "open_locked", True)
    )
    tier(AccessTier.VIEW)

    _send(studio_user, opened, ToggleStageView)
    assert _view_on_screen(studio_user) == "stage"
    _send(studio_user, opened, ToggleStageView)
    assert _view_on_screen(studio_user) == "patch"


# ---------------------------------------------------------------------------
# the selection across views
# ---------------------------------------------------------------------------


async def test_the_selection_follows_to_the_stage_as_far_as_the_stage_shows_it(studio_user, studio) -> None:
    opened = await open_graph_editor(studio_user, studio, nodes=[_PRINT, _PRINT], prepare=_on_stage(0))
    on_stage, off_stage = opened.nodes
    _select(studio_user, on_stage, off_stage, active=on_stage)

    _show(studio_user, "stage")

    edit = _edit_state(opened)
    assert edit.selected_nodes == {on_stage}
    assert edit.active_node is not None
    assert edit.active_node.node_id == on_stage


async def test_an_active_node_the_stage_does_not_show_is_no_longer_active(studio_user, studio) -> None:
    """The panels show nothing for it: the user could not see what they edit."""
    opened = await open_graph_editor(studio_user, studio, nodes=[_PRINT, _PRINT], prepare=_on_stage(0))
    on_stage, off_stage = opened.nodes
    _select(studio_user, on_stage, off_stage, active=off_stage)

    _show(studio_user, "stage")

    assert _edit_state(opened).active_node is None
    assert opened.session.context.active_component is None


async def test_the_browser_is_told_each_views_selection(studio_user, studio) -> None:
    """The canvas left selects nothing; the canvas shown selects what the session kept."""
    opened = await open_graph_editor(studio_user, studio, nodes=[_PRINT, _PRINT], prepare=_on_stage(0))
    on_stage, off_stage = opened.nodes
    patch = canvas_of(studio_user)
    _select(studio_user, on_stage, off_stage, active=on_stage)
    log = record_browser(studio_user)

    _show(studio_user, "stage")

    stage = canvas_of(studio_user)
    assert _selection_sent(log, patch) == set()
    assert _selection_sent(log, stage) == {on_stage}


def _selection_sent(log: Any, canvas: Any) -> set[str] | None:
    """The node selection the server last sent ``canvas``, or ``None`` when it sent none."""
    sent = [
        event["data"]["nodes"]
        for name, args in log.methods_run_on(canvas)
        if name == "handleSyncEvent"
        for event in args
        if event["event_type"] == "syncSelections"
    ]
    return set(sent[-1]) if sent else None


async def test_switching_the_view_hides_the_selection_toolbar(studio_user, studio) -> None:
    opened = await open_graph_editor(studio_user, studio, nodes=[_PRINT])
    _select(studio_user, opened.nodes[0], active=opened.nodes[0])
    browser_sends(studio_user, SelectionBoundsEvent(left=10, top=100, right=200, bottom=180))
    assert _open_toolbars(studio_user) == 1

    _show(studio_user, "stage")

    assert _open_toolbars(studio_user) == 0


# ---------------------------------------------------------------------------
# the lock
# ---------------------------------------------------------------------------


async def test_the_lock_reaches_both_views(studio_user, studio) -> None:
    opened = await open_graph_editor(studio_user, studio)
    _show(studio_user, "stage")
    _show(studio_user, "patch")

    _send(studio_user, opened, ToggleLock)

    assert [c.props["levelMode"] for c in canvases_of(studio_user, opened)] == [LevelMode.OPERATE.value] * 2


async def test_a_stage_first_shown_after_the_lock_is_locked(studio_user, studio) -> None:
    opened = await open_graph_editor(studio_user, studio)
    _send(studio_user, opened, ToggleLock)

    _show(studio_user, "stage")

    assert canvas_of(studio_user).props["levelMode"] == LevelMode.OPERATE.value


async def test_a_view_shown_again_shows_the_tier_the_session_has_now(studio_user, studio, tier) -> None:
    """The principal's tier can change while a view is out of sight."""
    await open_graph_editor(studio_user, studio)
    _show(studio_user, "stage")
    tier(AccessTier.OPERATE)

    _show(studio_user, "patch")

    assert canvas_of(studio_user).props["levelMode"] == LevelMode.OPERATE.value


async def test_locking_keeps_the_selection(studio_user, studio) -> None:
    """Selecting is looking; only acting on the selection needs edit."""
    opened = await open_graph_editor(studio_user, studio, nodes=[_PRINT])
    node = opened.nodes[0]
    _select(studio_user, node, active=node)

    _send(studio_user, opened, ToggleLock)

    edit = _edit_state(opened)
    assert edit.selected_nodes == {node}
    assert edit.active_node is not None
    assert edit.active_node.node_id == node


@pytest.mark.parametrize("locked", [False, True], ids=["unlocked", "locked"])
async def test_a_command_on_the_stage_is_gated_as_on_the_patch(studio_user, studio, locked) -> None:
    opened = await open_graph_editor(
        studio_user, studio, nodes=[_PRINT], prepare=_on_stage(0, open_view="stage")
    )
    node = opened.nodes[0]
    _select(studio_user, node, active=node)
    if locked:
        _send(studio_user, opened, ToggleLock)

    _send(studio_user, opened, Delete)

    assert (opened.entry.graph.get_node_wrapper(node) is not None) is locked


# ---------------------------------------------------------------------------
# where a view looks
# ---------------------------------------------------------------------------


async def test_an_empty_stage_looks_at_its_origin_corner(studio_user, studio) -> None:
    """The stage's origin sits away from the canvas corner; its cards are placed from there."""
    await open_graph_editor(studio_user, studio, nodes=[_PRINT])
    _show(studio_user, "stage")
    stage = canvas_of(studio_user)
    log = record_browser(studio_user)

    _browser_reports_viewport(studio_user, stage, 1.0, 0.0, 0.0)

    assert _zoom_moves(log, stage)[0] == ("centerOn", [STAGE.origin + 400, STAGE.origin + 300])


async def test_a_stage_with_nodes_fits_them(studio_user, studio) -> None:
    await open_graph_editor(studio_user, studio, nodes=[_PRINT], prepare=_on_stage(0))
    _show(studio_user, "stage")
    stage = canvas_of(studio_user)
    log = record_browser(studio_user)

    _browser_reports_viewport(studio_user, stage, 1.0, 0.0, 0.0)

    assert _zoom_moves(log, stage)[0] == ("fitToContent", [])


async def test_an_empty_patch_looks_at_the_middle_of_the_canvas(studio_user, studio) -> None:
    await open_graph_editor(studio_user, studio)
    patch = canvas_of(studio_user)
    log = record_browser(studio_user)

    _browser_reports_viewport(studio_user, patch, 1.0, 0.0, 0.0)

    assert _zoom_moves(log, patch)[0] == ("centerOn", [3750, 3750])


async def test_a_large_graph_fits_where_its_nodes_were_saved_then_its_cards(studio_user, studio) -> None:
    """Its cards arrive in chunks; fitting the saved positions first lands each in view as it comes."""
    from haybale_graph_editor.editors.graph_editor import CHUNKED_LOAD_THRESHOLD

    await open_graph_editor(studio_user, studio, nodes=[_PRINT] * CHUNKED_LOAD_THRESHOLD)
    patch = canvas_of(studio_user)
    log = record_browser(studio_user)

    _browser_reports_viewport(studio_user, patch, 1.0, 0.0, 0.0)

    first, args = _zoom_moves(log, patch)[0]
    assert first == "fitToRect"
    assert args[:2] == [10.0, 10.0]  # the first node's saved position
    assert await eventually(lambda: ("fitToContent", []) in _zoom_moves(log, patch))


# ---------------------------------------------------------------------------
# a redraw, and closing the editor
# ---------------------------------------------------------------------------


async def test_a_redraw_brings_each_view_back_where_it_looked(studio_user, studio) -> None:
    """A slot redraws its editor when the editor's class is reloaded; the canvases are built anew."""
    (opened,) = (await open_graph_tabs(studio_user, studio, [[_PRINT]])).graphs
    _browser_reports_viewport(studio_user, canvas_of(studio_user), 1.0, 0.0, 0.0)  # mounted: fitted
    _browser_reports_viewport(studio_user, canvas_of(studio_user), 1.5, -10.0, -20.0)
    _show(studio_user, "stage")
    _browser_reports_viewport(studio_user, canvas_of(studio_user), 1.0, 0.0, 0.0)
    _browser_reports_viewport(studio_user, canvas_of(studio_user), 0.5, -30.0, -40.0)
    old = canvases_of(studio_user, opened)
    log = record_browser(studio_user)

    with studio_user:
        opened.wrapper.redraw()

    assert _view_on_screen(studio_user) == "stage"
    canvases = canvases_of(studio_user, opened)
    assert not {id(c) for c in canvases} & {id(c) for c in old}
    patch, stage = sorted(canvases, key=_view)
    for canvas in (patch, stage):
        _browser_reports_viewport(studio_user, canvas, 1.0, 0.0, 0.0)
    assert _zoom_moves(log, patch)[:2] == [("setZoom", [1.5]), ("setPan", [-10.0, -20.0])]
    assert _zoom_moves(log, stage)[:2] == [("setZoom", [0.5]), ("setPan", [-30.0, -40.0])]


async def test_a_redraw_leaves_a_view_never_shown_unbuilt(studio_user, studio) -> None:
    (opened,) = (await open_graph_tabs(studio_user, studio, [[]])).graphs
    old = canvas_of(studio_user)

    with studio_user:
        opened.wrapper.redraw()

    assert canvas_of(studio_user) is not old
    assert [_view(c) for c in canvases_of(studio_user, opened)] == ["patch"]


async def test_a_redraw_lets_go_of_the_canvases_it_replaces(studio_user, studio) -> None:
    """A canvas let go of no longer follows the graph, which would draw each change for nobody."""
    (opened,) = (await open_graph_tabs(studio_user, studio, [[_PRINT]])).graphs
    _browser_reports_viewport(studio_user, canvas_of(studio_user), 1.0, 0.0, 0.0)
    _show(studio_user, "stage")
    _browser_reports_viewport(studio_user, canvas_of(studio_user), 1.0, 0.0, 0.0)
    followers = _followers(opened)  # both views come back: each looked somewhere

    with studio_user:
        opened.wrapper.redraw()

    assert _followers(opened) == followers


async def test_closing_the_editor_lets_go_of_both_views(studio_user, studio) -> None:
    tabs = await open_graph_tabs(studio_user, studio, [[_PRINT], [_PRINT]])
    opened = tabs.graphs[0]
    patch_only = _followers(opened)
    _show(studio_user, "stage")
    per_view = _followers(opened) - patch_only

    tabs.close(studio_user, opened)

    assert await eventually(lambda: not tabs.is_open(studio_user, opened))
    assert _followers(opened) == patch_only - per_view


def _followers(opened: OpenGraph) -> int:
    """How many listeners the graph tells of each change it validates."""
    return opened.entry.graph.get_validation_stats()["subscriber_count"]


# ---------------------------------------------------------------------------
# a level replaced under its key
# ---------------------------------------------------------------------------


async def test_a_save_of_the_macro_keeps_the_view_and_where_each_looked(studio_user, studio, macros) -> None:
    opened = await _in_blur(studio_user, studio)
    _browser_reports_viewport(studio_user, canvas_of(studio_user), 1.0, 0.0, 0.0)  # mounted: fitted
    _browser_reports_viewport(studio_user, canvas_of(studio_user), 1.5, -10.0, -20.0)
    _show(studio_user, "stage")
    _browser_reports_viewport(studio_user, canvas_of(studio_user), 1.0, 0.0, 0.0)
    _browser_reports_viewport(studio_user, canvas_of(studio_user), 0.5, -30.0, -40.0)
    old = canvas_of(studio_user)
    heard = _listen(opened, GraphDataMutated)
    log = record_browser(studio_user)

    macros.save("Blur", _blur_with_another_node())
    assert await eventually(lambda: heard and canvas_of(studio_user) is not old)

    assert _view_on_screen(studio_user) == "stage"
    stage = canvas_of(studio_user)
    _browser_reports_viewport(studio_user, stage, 1.0, 0.0, 0.0)
    assert _zoom_moves(log, stage)[:2] == [("setZoom", [0.5]), ("setPan", [-30.0, -40.0])]
    _show(studio_user, "patch")
    patch = canvas_of(studio_user)
    _browser_reports_viewport(studio_user, patch, 1.0, 0.0, 0.0)
    assert _zoom_moves(log, patch)[:2] == [("setZoom", [1.5]), ("setPan", [-10.0, -20.0])]


@pytest.mark.usefixtures("macros")
async def test_undoing_edit_instance_locks_both_views(studio_user, studio) -> None:
    opened = await _in_blur(studio_user, studio)
    _show(studio_user, "stage")
    _send(studio_user, opened, ToggleLock)
    _accept(studio_user, _confirm(studio_user))
    assert {c.props["levelMode"] for c in _level_canvases(studio_user, opened)} == {LevelMode.EDIT.value}

    _undo(studio_user, opened)

    assert {c.props["levelMode"] for c in _level_canvases(studio_user, opened)} == {LevelMode.OPERATE.value}


def _level_canvases(user: Any, opened: OpenGraph) -> list[Any]:
    """Both canvases of the level on screen: the one shown and its sibling view."""
    shown = canvas_of(user, opened)
    panels = shown
    while not isinstance(panels, ui.tab_panels) or panels.props.get("keep-alive") is None:
        panels = panels.parent_slot.parent
    return [c for c in canvases_of(user, opened) if id(c) in {id(el) for el in panels.descendants()}]


# ---------------------------------------------------------------------------
# two panes, one session
# ---------------------------------------------------------------------------


async def test_a_click_on_the_stage_of_the_other_pane_moves_the_session_there(studio_user, studio) -> None:
    """The pointer is on that canvas, whatever pane the session was in before."""
    left, right = (
        pane.graphs[0] for pane in await open_side_by_side(studio_user, studio, [[_PRINT]], [[_PRINT]])
    )
    _show(studio_user, "stage", right)
    _select(studio_user, left.nodes[0], active=left.nodes[0], opened=left)
    assert _edit_state(left).active_graph is left.entry.graph

    _select(studio_user, right.nodes[0], active=right.nodes[0], opened=right)

    assert _edit_state(right).active_graph is right.entry.graph


async def test_clicking_the_view_switch_of_the_other_pane_moves_the_session_there(
    studio_user, studio
) -> None:
    left, right = (
        pane.graphs[0] for pane in await open_side_by_side(studio_user, studio, [[_PRINT]], [[_PRINT]])
    )
    _select(studio_user, left.nodes[0], active=left.nodes[0], opened=left)

    _show(studio_user, "stage", right)

    assert _edit_state(right).active_graph is right.entry.graph


# ---------------------------------------------------------------------------
# what only a level's first canvas does
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("first", ["patch", "stage"])
async def test_a_load_reports_its_compatibility_once(studio_user, studio, first) -> None:
    def prepare(entry: Any) -> None:
        entry.graph.props.open_view = first
        entry.graph.library_compatibility_findings = ["a library is newer than the graph"]

    await open_graph_editor(studio_user, studio, prepare=prepare)
    assert len(studio_user.notify.messages) == 1

    _show(studio_user, "stage" if first == "patch" else "patch")

    assert len(studio_user.notify.messages) == 1


@pytest.mark.parametrize("first", ["patch", "stage"])
async def test_a_redraw_of_the_selected_node_tells_the_panels_once(studio_user, studio, first) -> None:
    """Once, though both views redraw its card: the panels rebuild once."""
    opened = await open_graph_editor(
        studio_user, studio, nodes=[_PRINT], prepare=_on_stage(0, open_view=first)
    )
    node = opened.nodes[0]
    _show(studio_user, "stage" if first == "patch" else "patch")
    _select(studio_user, node, active=node)
    heard = _listen(opened, ActiveNodeRedrawn)
    redrawn = _redraws_of(opened, node)

    opened.entry.graph.get_node_wrapper(node).redraw()

    assert await eventually(lambda: redrawn), "the card was never redrawn"
    assert len(heard) == 1


async def test_a_redraw_of_another_node_tells_the_panels_nothing(studio_user, studio) -> None:
    opened = await open_graph_editor(studio_user, studio, nodes=[_PRINT, _PRINT])
    selected, other = opened.nodes
    _select(studio_user, selected, active=selected)
    heard = _listen(opened, ActiveNodeRedrawn)
    redrawn = _redraws_of(opened, other)

    opened.entry.graph.get_node_wrapper(other).redraw()

    assert await eventually(lambda: redrawn), "the card was never redrawn"
    assert heard == []


def _redraws_of(opened: OpenGraph, node: str) -> list[Any]:
    """Each validation batch from now on that redraws ``node``; the canvases drew it before it lands here.

    The canvases subscribed to the graph's validation before this, so they see each batch first.
    """
    batches: list[Any] = []

    def seen(result: Any) -> None:
        if result.nodes.get(node) is ChangeReason.NODE_REDRAW_REQUESTED:
            batches.append(result)

    graph = opened.entry.graph
    graph.force_validation()  # the nodes added before the draw, as a graph opened from its file is
    graph.subscribe_to_validation(seen)
    return batches
