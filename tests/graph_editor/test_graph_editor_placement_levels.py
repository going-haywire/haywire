"""Levels inside a macro placement: opened locked, never unlocked in place, following the macro's file.

A real editor over a real haystack graph holding real placements of macros registered from a
folder (``tests/graph_editor/real_editor.py``). A placement's interior is the macro file's, so
its level opens locked; unlocking the placement's own level asks first and detaches it into a
Group of the document ("Edit Instance"), and a Group nested deeper never unlocks. A save of the
macro's file replaces every placement's interior, and an open level follows it there; a detach
moves the interior to a new key, and the open level follows it there too.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from nicegui import ui
from nicegui.testing.user_interaction import UserInteraction

from haybale_graph_editor.states.edit_state import EditState
from haywire.core.access import AccessTier, LevelMode, access_provider, set_access_provider
from haywire.core.signals import GraphDataMutated, RevealGraphInstance, SubgraphNavigation, ToggleLock, Undo
from haywire.ui.components.graph.event_definitions import (
    DetachFromMacroEvent,
    EnterGroupEvent,
    SelectionChangedEvent,
)
from haywire.ui.components.popup.popup import Popup
from haywire.ui.components.zoom.pan import ZoomPanContainer
from haywire.ui.elements.icons import AppIcon as icon
from tests.access_stubs import TierStub
from tests.core.test_macro.test_detach_placement import _document as _blur_document
from tests.core.test_macro.test_detach_placement import _identity
from tests.core.test_macro.test_macro_reload import _modified
from tests.graph_editor.real_editor import (
    OpenGraph,
    _shown,
    browser_sends,
    canvas_of,
    level_bar,
    open_graph_editor,
    open_graph_tabs,
    open_in_two_sessions,
    record_browser,
)
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_PRINT = "haybale-testing:node:PrintProbeNode"
_INPUT = "haywire-core:node:SubgraphInputNode"
_OUTPUT = "haywire-core:node:SubgraphOutputNode"
_CARD = "haywire-core:node:GraphNode"
_BLUR = "testlib:macro:Blur"  # a Print node between its boundaries
_NEST = "testlib:macro:Nest"  # a Group "Inner" between its boundaries, a Print node inside it


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def tier() -> Iterator[Any]:
    """Set the principal's tier for the rest of the test: ``tier(AccessTier.VIEW)``; restored after."""
    previous = access_provider()
    yield lambda t: set_access_provider(TierStub(lambda _name: t))
    set_access_provider(previous)


def _nest_document(library_system: Any) -> dict[str, Any]:
    """The document of a macro holding a Group, serialized from a real graph.

    Each call makes new node ids and a new Group key, as a save of an edited macro does.
    """
    from haywire.core.graph.base import BaseGraph
    from haywire.core.graph.editor import Editor
    from haywire.core.graph.scheduler import SyncScheduler

    graph = BaseGraph(filestem="nest", validation_scheduler=SyncScheduler())
    editor = Editor(graph, library_system.get_node_factory())
    editor.create_wrapper(_INPUT, position=(0, 0))
    editor.create_wrapper(_OUTPUT, position=(400, 0))
    inner = editor.create_wrapper(_PRINT, position=(200, 0))
    assert inner is not None
    card, refusal = editor.collapse_to_group([inner.node_id], _CARD, _INPUT, _OUTPUT, label="Inner")
    assert card is not None, refusal
    graph.force_validation()
    document = {**graph.to_dict(), "meta": {"description": ""}}
    graph.cleanup()  # its nodes would hear every later reload of their class on the worker
    return document


class Macros:
    """The macro folder of a test: ``Blur`` and ``Nest``, registered; ``save`` stands for a studio save."""

    def __init__(self, folder: Path, library_system: Any) -> None:
        self.folder = folder
        self.library_system = library_system
        self.identity = _identity(folder)
        self.registry = library_system.get_macro_registry()

    def write(self, name: str, document: dict[str, Any]) -> Path:
        path = self.folder / f"{name}.hwm"
        path.write_text(json.dumps(document))
        return path

    def save(self, name: str, document: dict[str, Any]) -> None:
        """Write ``document`` as the macro ``name``'s file and deliver the event the file watcher does."""
        _modified(self.registry, self.write(name, document), self.identity)


@pytest.fixture
def macros(tmp_path, library_system) -> Iterator[Macros]:
    folder = tmp_path / "macros"
    folder.mkdir()
    made = Macros(folder, library_system)
    made.write("Blur", _blur_document())
    made.write("Nest", _nest_document(library_system))
    made.registry.add_folder(str(folder), made.identity)
    try:
        yield made
    finally:
        made.registry.remove_folder(str(folder), made.identity)


def _blur_with_another_node() -> dict[str, Any]:
    document = _blur_document()
    document["nodes"]["second"] = {"node_id": "second", "registry_key": _PRINT}
    return document


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _mode(opened: OpenGraph) -> LevelMode:
    return opened.session.context.level_mode


def _edit_state(opened: OpenGraph) -> Any:
    return opened.session.context.data[EditState]


def _listen(opened: OpenGraph, signal_type: type) -> list[Any]:
    heard: list[Any] = []
    opened.session.subscribe(signal_type, heard.append)
    return heard


def _enter(user: Any, node: str, opened: OpenGraph | None = None) -> None:
    browser_sends(user, EnterGroupEvent(node_id=node), opened)


def _select(user: Any, node: str) -> None:
    browser_sends(user, SelectionChangedEvent(selectedNodes=[node], selectedEdges=[], activeNodeId=node))


def _lock(user: Any, opened: OpenGraph) -> None:
    """Toggle the lock of the level on screen, as the shell's lock command does."""
    with user:
        opened.session.publish(ToggleLock(binding_id=opened.wrapper.editor_binding_id))


def _undo(user: Any, opened: OpenGraph) -> None:
    with user:
        opened.session.publish(Undo(binding_id=opened.wrapper.editor_binding_id))


def _interior(opened: OpenGraph, node: str | None = None) -> Any:
    """The graph inside the card ``node`` of the document (its first node by default)."""
    card = opened.entry.graph.get_node_wrapper(node or opened.nodes[0])
    return card.node.resolve_definition()


def _inner_card(interior: Any) -> str:
    """The id of the Group card inside ``interior``."""
    (card,) = [w.node_id for w in interior.node_wrappers.values() if w.registry_key == _CARD]
    return card


def _print_node(graph: Any) -> str:
    (node,) = [w.node_id for w in graph.node_wrappers.values() if w.registry_key == _PRINT]
    return node


def _parent(element: Any) -> Any:
    return element.parent_slot.parent if element.parent_slot is not None else None


def _header_button(user: Any, *icons: str) -> Any:
    """The button showing one of ``icons`` in the header of the editor on screen, hidden or not."""
    (button,) = [
        el
        for el in user.client.elements.values()
        if isinstance(el, ui.button) and el.props.get("icon") in icons and _shown(_parent(el))
    ]
    return button


def _lock_button(user: Any) -> Any:
    """The lock button in the header of the editor on screen."""
    return _header_button(user, icon.locked, icon.unlocked)


def _confirm(user: Any) -> Popup:
    """The confirm that is open, as the user sees it."""
    (popup,) = [p for p in user.client.elements.values() if isinstance(p, Popup) and p.is_open]
    return popup


def _confirms_open(user: Any) -> int:
    return len([p for p in user.client.elements.values() if isinstance(p, Popup) and p.is_open])


def _accept(user: Any, popup: Popup) -> None:
    """Click the confirm's accepting button, the last of its row."""
    buttons = [b for b in popup.descendants() if isinstance(b, ui.button)]
    UserInteraction(user, {buttons[-1]}, None).click()


def _zoom(user: Any) -> ZoomPanContainer:
    """The zoom-and-pan container of the canvas on screen."""
    (zoom,) = [el for el in user.client.elements.values() if isinstance(el, ZoomPanContainer) and _shown(el)]
    return zoom


def _browser_reports_viewport(user: Any, zoom: float, pan_x: float, pan_y: float) -> None:
    """Report where the canvas on screen looks, as the browser does after each settled gesture."""
    args = {"zoom": zoom, "panX": pan_x, "panY": pan_y, "width": 800, "height": 600}
    UserInteraction(user, {_zoom(user)}, None).trigger("transformChanged", args)


async def _in_blur(user: Any, studio: Any) -> OpenGraph:
    """An editor whose document holds one placement of Blur, entered."""
    opened = await open_graph_editor(user, studio, nodes=[_BLUR])
    _enter(user, opened.nodes[0])
    return opened


async def _in_inner(user: Any, studio: Any) -> OpenGraph:
    """An editor whose document holds one placement of Nest, entered, and the Group inside it entered."""
    opened = await open_graph_editor(user, studio, nodes=[_NEST])
    _enter(user, opened.nodes[0])
    _enter(user, _inner_card(_interior(opened)))
    return opened


async def _after_a_broadcast(opened: OpenGraph, heard: list[Any]) -> None:
    """Wait for the ``GraphDataMutated`` the graph's validation broadcasts after an edit or a reload."""
    assert await eventually(lambda: heard), "the graph was never validated"


# ---------------------------------------------------------------------------
# the placement's own level: Edit Instance
# ---------------------------------------------------------------------------


@pytest.mark.usefixtures("macros")
@pytest.mark.parametrize(("granted", "enabled"), [(AccessTier.EDIT, True), (AccessTier.OPERATE, False)])
async def test_the_lock_on_a_placement_can_be_clicked_with_edit_only(
    studio_user, studio, tier, granted, enabled
) -> None:
    tier(granted)
    await _in_blur(studio_user, studio)

    assert _lock_button(studio_user).enabled is enabled


@pytest.mark.usefixtures("macros")
async def test_unlocking_a_placement_without_edit_is_refused(studio_user, studio, tier) -> None:
    tier(AccessTier.OPERATE)
    opened = await _in_blur(studio_user, studio)

    _lock(studio_user, opened)

    assert _confirms_open(studio_user) == 0
    assert _mode(opened) is LevelMode.OPERATE


@pytest.mark.usefixtures("macros")
async def test_confirming_edit_instance_makes_the_placement_a_group_and_unlocks_it(
    studio_user, studio
) -> None:
    opened = await _in_blur(studio_user, studio)
    interior, canvas = _interior(opened), canvas_of(studio_user)

    _lock(studio_user, opened)
    _accept(studio_user, _confirm(studio_user))

    assert interior.template_key is None  # the document owns the interior now ...
    assert interior.origin is not None  # ... and remembers the macro it came from
    assert _mode(opened) is LevelMode.EDIT
    assert level_bar(studio_user).tabs == [opened.entry.display_name, "Blur"]
    assert canvas_of(studio_user) is canvas  # the same level, followed to the Group's key


@pytest.mark.usefixtures("macros")
async def test_the_confirm_names_the_macro_not_the_card(studio_user, studio) -> None:
    """The card can be renamed; the confirm says which macro the placement stops following."""
    opened = await open_graph_editor(studio_user, studio, nodes=[_BLUR])
    opened.entry.graph.get_node_wrapper(opened.nodes[0]).node.props.label = "Sharpen"
    _enter(studio_user, opened.nodes[0])

    _lock(studio_user, opened)

    text = " ".join(el.text for el in _confirm(studio_user).descendants() if isinstance(el, ui.label))
    assert "Blur" in text
    assert "Sharpen" not in text


@pytest.mark.usefixtures("macros")
async def test_a_confirm_accepted_after_edit_was_withdrawn_changes_nothing(
    studio_user, studio, tier
) -> None:
    tier(AccessTier.EDIT)
    opened = await _in_blur(studio_user, studio)
    _lock(studio_user, opened)
    popup = _confirm(studio_user)
    tier(AccessTier.OPERATE)

    _accept(studio_user, popup)

    assert _interior(opened).template_key == _BLUR
    assert _mode(opened) is LevelMode.OPERATE


# ---------------------------------------------------------------------------
# deeper inside a placement
# ---------------------------------------------------------------------------


@pytest.mark.usefixtures("macros")
async def test_a_group_inside_a_placement_opens_locked(studio_user, studio) -> None:
    opened = await _in_inner(studio_user, studio)

    assert level_bar(studio_user).tabs == [opened.entry.display_name, "Nest", "Inner"]
    assert _mode(opened) is LevelMode.OPERATE
    assert canvas_of(studio_user).props["levelMode"] == LevelMode.OPERATE.value


@pytest.mark.usefixtures("macros")
async def test_the_lock_command_never_unlocks_a_group_inside_a_placement(studio_user, studio, tier) -> None:
    """Not even for an admin: it is the macro file's, and only Edit Macro… changes it."""
    tier(AccessTier.ADMIN)
    opened = await _in_inner(studio_user, studio)

    _lock(studio_user, opened)

    assert _mode(opened) is LevelMode.OPERATE
    assert _confirms_open(studio_user) == 0  # nothing to detach here
    assert studio_user.notify.messages  # the user is told why


@pytest.mark.usefixtures("macros")
async def test_a_navigation_asking_to_unlock_a_group_inside_a_placement_leaves_it_locked(
    studio_user, studio, tier
) -> None:
    tier(AccessTier.ADMIN)
    opened = await open_graph_editor(studio_user, studio, nodes=[_NEST])
    _enter(studio_user, opened.nodes[0])
    interior = _interior(opened)

    with studio_user:
        opened.session.publish(
            SubgraphNavigation(graph_id=interior.graph_id, node_id=_inner_card(interior), unlocked=True)
        )

    assert level_bar(studio_user).shown == "Inner"
    assert _mode(opened) is LevelMode.OPERATE


@pytest.mark.usefixtures("macros")
async def test_the_lock_inside_a_placement_cannot_be_clicked_even_with_admin(
    studio_user, studio, tier
) -> None:
    tier(AccessTier.ADMIN)
    await _in_inner(studio_user, studio)

    assert _lock_button(studio_user).enabled is False


@pytest.mark.usefixtures("macros")
async def test_revealing_a_node_inside_a_placement_opens_its_level_locked(studio_user, studio) -> None:
    opened = await open_graph_editor(studio_user, studio, nodes=[_BLUR])
    interior = _interior(opened)

    with studio_user:
        opened.session.publish(
            RevealGraphInstance(graph_id=interior.graph_id, node_id=_print_node(interior))
        )

    assert level_bar(studio_user).shown == "Blur"
    assert _mode(opened) is LevelMode.OPERATE


# ---------------------------------------------------------------------------
# a save of the macro's file
# ---------------------------------------------------------------------------


async def test_a_save_of_the_macro_shows_the_new_interior_on_the_open_level(
    studio_user, studio, macros
) -> None:
    opened = await _in_blur(studio_user, studio)
    old = _interior(opened)
    heard = _listen(opened, GraphDataMutated)

    macros.save("Blur", _blur_with_another_node())
    await _after_a_broadcast(opened, heard)

    assert _interior(opened) is not old
    assert level_bar(studio_user).tabs == [opened.entry.display_name, "Blur"]
    assert level_bar(studio_user).shown == "Blur"
    assert _edit_state(opened).active_graph is _interior(opened)
    assert _mode(opened) is LevelMode.OPERATE


async def test_a_level_fits_its_content_the_first_time_it_is_shown(studio_user, studio, macros) -> None:
    await _in_blur(studio_user, studio)
    browser = record_browser(studio_user)

    _browser_reports_viewport(studio_user, 1.0, 0.0, 0.0)  # the canvas has mounted

    assert "fitToContent" in [name for name, _ in browser.methods_run_on(_zoom(studio_user))]


async def test_the_new_canvas_after_a_save_looks_where_the_old_one_did(studio_user, studio, macros) -> None:
    """The user was looking at the interior when it changed; refitting would move them."""
    opened = await _in_blur(studio_user, studio)
    _browser_reports_viewport(studio_user, 1.0, 0.0, 0.0)
    _browser_reports_viewport(studio_user, 1.5, -4000.0, -3500.0)  # the user zoomed and panned
    heard = _listen(opened, GraphDataMutated)
    macros.save("Blur", _blur_with_another_node())
    await _after_a_broadcast(opened, heard)
    browser = record_browser(studio_user)

    _browser_reports_viewport(studio_user, 1.0, 0.0, 0.0)  # the new canvas has mounted

    calls = browser.methods_run_on(_zoom(studio_user))
    assert ("setZoom", [1.5]) in calls
    assert ("setPan", [-4000.0, -3500.0]) in calls
    assert "fitToContent" not in [name for name, _ in calls]


async def test_a_save_of_the_macro_drops_the_selection_inside_the_old_interior(
    studio_user, studio, macros
) -> None:
    """The selected node is in the interior the save replaced; nothing on screen holds it any more."""
    opened = await _in_blur(studio_user, studio)
    _select(studio_user, _print_node(_interior(opened)))
    heard = _listen(opened, GraphDataMutated)

    macros.save("Blur", _blur_with_another_node())
    await _after_a_broadcast(opened, heard)

    assert _edit_state(opened).selected_nodes == set()
    assert _edit_state(opened).active_node is None


async def test_a_save_of_the_macro_leaves_a_level_in_the_background_there(
    studio_user, studio, macros
) -> None:
    opened = await _in_blur(studio_user, studio)
    level_bar(studio_user).click(studio_user, opened.entry.display_name)
    heard = _listen(opened, GraphDataMutated)

    macros.save("Blur", _blur_with_another_node())
    await _after_a_broadcast(opened, heard)

    assert level_bar(studio_user).shown == opened.entry.display_name
    level_bar(studio_user).click(studio_user, "Blur")
    assert _edit_state(opened).active_graph is _interior(opened)  # the new interior


async def test_a_save_of_the_macro_closes_a_group_open_inside_the_old_interior(
    studio_user, studio, macros
) -> None:
    """A save makes new keys for the macro's own Groups, so the Group open before is gone."""
    opened = await _in_inner(studio_user, studio)
    heard = _listen(opened, GraphDataMutated)

    macros.save("Nest", _nest_document(macros.library_system))
    await _after_a_broadcast(opened, heard)

    assert level_bar(studio_user).tabs == [opened.entry.display_name, "Nest"]
    assert level_bar(studio_user).shown == "Nest"
    assert _edit_state(opened).active_graph is _interior(opened)


# ---------------------------------------------------------------------------
# a detached placement
# ---------------------------------------------------------------------------


@pytest.mark.usefixtures("macros")
async def test_detaching_from_the_menu_takes_the_level_already_open_along(studio_user, studio) -> None:
    """The navigation that follows a detach must not open a second level for the same Group."""
    opened = await _in_blur(studio_user, studio)
    canvas = canvas_of(studio_user)
    level_bar(studio_user).click(studio_user, opened.entry.display_name)

    browser_sends(studio_user, DetachFromMacroEvent(node_id=opened.nodes[0]))

    assert level_bar(studio_user).tabs == [opened.entry.display_name, "Blur"]
    assert level_bar(studio_user).shown == "Blur"
    assert canvas_of(studio_user) is canvas
    assert _mode(opened) is LevelMode.EDIT


@pytest.mark.usefixtures("macros")
async def test_the_header_follows_the_unlock_after_a_detach_from_the_menu(studio_user, studio) -> None:
    """The level taken along was locked; its lock and undo buttons show it unlocked once it is."""
    opened = await _in_blur(studio_user, studio)
    level_bar(studio_user).click(studio_user, opened.entry.display_name)

    browser_sends(studio_user, DetachFromMacroEvent(node_id=opened.nodes[0]))

    assert _lock_button(studio_user).props["icon"] == icon.unlocked
    assert _header_button(studio_user, "undo").visible  # the detach can be undone from here


@pytest.mark.usefixtures("macros")
async def test_detaching_from_the_menu_opens_the_group(studio_user, studio) -> None:
    opened = await open_graph_editor(studio_user, studio, nodes=[_BLUR])

    browser_sends(studio_user, DetachFromMacroEvent(node_id=opened.nodes[0]))

    assert level_bar(studio_user).shown == "Blur"
    assert _mode(opened) is LevelMode.EDIT


@pytest.mark.usefixtures("macros")
async def test_a_detach_in_another_window_leaves_this_windows_level_locked(studio_user, studio) -> None:
    """Only the window that asked unlocks; this one's level follows the Group and stays as it was."""
    here, there = await open_in_two_sessions(studio_user, studio, nodes=[_BLUR])
    _enter(studio_user, here.nodes[0], here)
    canvas = canvas_of(studio_user, here)
    heard = _listen(here, GraphDataMutated)

    browser_sends(studio_user, DetachFromMacroEvent(node_id=there.nodes[0]), there)
    await _after_a_broadcast(here, heard)

    assert level_bar(studio_user, here).tabs == [here.entry.display_name, "Blur"]
    assert canvas_of(studio_user, here) is canvas
    assert _mode(here) is LevelMode.OPERATE
    assert _mode(there) is LevelMode.EDIT


@pytest.mark.usefixtures("macros")
async def test_undoing_edit_instance_puts_the_placement_back_locked(studio_user, studio) -> None:
    opened = await _in_blur(studio_user, studio)
    canvas = canvas_of(studio_user)
    _lock(studio_user, opened)
    _accept(studio_user, _confirm(studio_user))

    _undo(studio_user, opened)

    assert _interior(opened).template_key == _BLUR
    assert level_bar(studio_user).tabs == [opened.entry.display_name, "Blur"]
    assert canvas_of(studio_user) is canvas
    assert _mode(opened) is LevelMode.OPERATE
    assert canvas.props["levelMode"] == LevelMode.OPERATE.value


@pytest.mark.usefixtures("macros")
async def test_undoing_edit_instance_keeps_the_selection(studio_user, studio) -> None:
    """The interior is the same graph before and after; only its lock changes."""
    opened = await _in_blur(studio_user, studio)
    node = _print_node(_interior(opened))
    _lock(studio_user, opened)
    _accept(studio_user, _confirm(studio_user))
    _select(studio_user, node)

    _undo(studio_user, opened)

    assert _edit_state(opened).selected_nodes == {node}


@pytest.mark.usefixtures("macros")
async def test_a_group_open_inside_a_placement_follows_edit_instance_and_can_then_unlock(
    studio_user, studio
) -> None:
    opened = await _in_inner(studio_user, studio)
    level_bar(studio_user).click(studio_user, "Nest")
    _lock(studio_user, opened)
    _accept(studio_user, _confirm(studio_user))

    level_bar(studio_user).click(studio_user, "Inner")
    _lock(studio_user, opened)

    assert level_bar(studio_user).tabs == [opened.entry.display_name, "Nest", "Inner"]
    assert _mode(opened) is LevelMode.EDIT  # no longer inside a placement


@pytest.mark.usefixtures("macros")
async def test_a_detach_in_a_graph_not_on_screen_leaves_the_session_where_it_is(studio_user, studio) -> None:
    """A detach can come from elsewhere (another window, an agent); the tab on screen keeps the session."""
    tabs = await open_graph_tabs(studio_user, studio, [[_BLUR], []])
    placed, other = tabs.graphs
    _enter(studio_user, placed.nodes[0])
    tabs.focus(studio_user, other)
    heard = _listen(other, GraphDataMutated)

    placed.entry.editor.detach_placement_from_macro(placed.nodes[0], _CARD)
    await _after_a_broadcast(other, heard)

    assert _edit_state(other).active_graph is other.entry.graph
    tabs.focus(studio_user, placed)
    assert level_bar(studio_user).tabs == [placed.entry.display_name, "Blur"]  # followed, not closed
