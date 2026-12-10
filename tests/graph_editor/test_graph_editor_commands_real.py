"""The graph editor's commands, sent as the shell sends them, checked on the graph they change.

A real editor over a real haystack graph (``tests/graph_editor/real_editor.py``): each test
publishes an editor command on the session and reads the graph, the document or the file
afterwards. The access tier is the one input faked: the principal's tier comes from the
studio's roster, outside the process's own code.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from nicegui.testing.user_interaction import UserInteraction

from haywire.api.workbench import hui
from haywire.core.access import AccessTier, access_provider, set_access_provider
from haywire.core.signals import (
    Copy,
    Cut,
    Delete,
    Duplicate,
    GraphDataMutated,
    Paste,
    Redo,
    Save,
    SelectAll,
    ToggleLock,
    ToggleStageView,
    Undo,
)
from haywire.core.undo.origin import StepOrigin
from tests.access_stubs import TierStub
from tests.graph_editor.real_editor import OpenGraph, open_graph_editor
from tests.ui.user_wait import eventually

pytestmark = pytest.mark.integration


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def tier() -> Iterator[Any]:
    """Set the principal's tier for the test: ``tier(AccessTier.VIEW)``; the provider is restored after."""
    previous = access_provider()
    yield lambda t: set_access_provider(TierStub(lambda _name: t))
    set_access_provider(previous)


def _node(opened: OpenGraph) -> str:
    """Add a node the way the node menu does: through the document's editor, so it is an edit."""
    from haywire.barn.builtin.nodes.annotation import AnnotationNode

    wrapper = opened.entry.editor.create_wrapper(
        AnnotationNode.class_identity.registry_key, position=(10, 10)
    )
    assert wrapper is not None
    # A user's next edit comes later than the history's grouping window; the fence says so.
    opened.entry.editor.add_fence()
    return wrapper.node_id


def _send(user: Any, opened: OpenGraph, *commands: Any) -> None:
    """Publish each command, a class or an instance, addressed to the editor's binding."""
    with user:
        for command in commands:
            if isinstance(command, type):
                command = command(binding_id=opened.wrapper.editor_binding_id)
            opened.session.publish(command)


def _paste(opened: OpenGraph, position: tuple[float, float] | None = (200.0, 200.0)) -> Paste:
    """The Paste the shell sends for a paste at ``position`` with no Haywire nodes on the OS clipboard."""
    return Paste(binding_id=opened.wrapper.editor_binding_id, position=position, text="")


def _count(opened: OpenGraph) -> int:
    return len(opened.entry.graph.node_wrappers)


@pytest.mark.anyio
async def test_delete_removes_the_selection_and_undo_and_redo_walk_the_history(studio_user, studio) -> None:
    opened = await open_graph_editor(studio_user, studio)
    _node(opened)

    _send(studio_user, opened, SelectAll, Delete)
    assert await eventually(lambda: _count(opened) == 0)
    _send(studio_user, opened, Undo)
    assert await eventually(lambda: _count(opened) == 1)
    _send(studio_user, opened, Redo)
    assert await eventually(lambda: _count(opened) == 0)


@pytest.mark.anyio
async def test_commands_before_the_first_draw_change_nothing(studio_user, studio) -> None:
    """A tab in the bar that was never activated has live handlers and no canvas yet."""
    opened = await open_graph_editor(studio_user, studio, drawn=False)
    _node(opened)

    _send(studio_user, opened, SelectAll, Copy, Cut, Duplicate, Delete, _paste(opened))
    await eventually(lambda: _count(opened) != 1, timeout_s=0.5)
    assert _count(opened) == 1
    assert not opened.wrapper.state.get_errors()


@pytest.mark.anyio
async def test_undo_is_credited_to_the_session_that_asked(studio_user, studio) -> None:
    """The history panel names who undid a step: the principal and the session, through the canvas."""
    opened = await open_graph_editor(studio_user, studio)
    _node(opened)

    _send(studio_user, opened, Undo)
    assert await eventually(lambda: _count(opened) == 0)
    context = opened.session.context
    move = opened.entry.editor.history_manager.last_move()
    assert move is not None
    assert move.origin == StepOrigin.of_session(context.principal, context.session_id)


@pytest.mark.anyio
async def test_an_undo_with_nothing_to_undo_announces_no_change(studio_user, studio) -> None:
    """``GraphDataMutated`` rebuilds every panel showing the graph; an undo that changed nothing mustn't."""
    opened = await open_graph_editor(studio_user, studio)
    announced: list[GraphDataMutated] = []
    opened.session.subscribe(GraphDataMutated, announced.append)

    _send(studio_user, opened, Undo)
    await eventually(lambda: bool(announced), timeout_s=0.5)
    assert announced == []

    _node(opened)
    _send(studio_user, opened, Undo)
    assert await eventually(lambda: bool(announced)), "an undo that changed the graph announces it"


@pytest.mark.anyio
async def test_duplicate_copies_the_selection(studio_user, studio) -> None:
    opened = await open_graph_editor(studio_user, studio)
    _node(opened)

    _send(studio_user, opened, SelectAll, Duplicate)
    assert await eventually(lambda: _count(opened) == 2)


@pytest.mark.anyio
async def test_copy_then_paste_adds_a_copy_at_the_pointer(studio_user, studio) -> None:
    opened = await open_graph_editor(studio_user, studio)
    _node(opened)

    _send(studio_user, opened, SelectAll, Copy, _paste(opened))
    assert await eventually(lambda: _count(opened) == 2)


@pytest.mark.anyio
async def test_cut_then_paste_puts_the_selection_back(studio_user, studio) -> None:
    opened = await open_graph_editor(studio_user, studio)
    _node(opened)

    _send(studio_user, opened, SelectAll, Cut)
    assert await eventually(lambda: _count(opened) == 0)
    _send(studio_user, opened, _paste(opened))
    assert await eventually(lambda: _count(opened) == 1)


@pytest.mark.anyio
async def test_a_paste_without_a_pointer_position_adds_nothing(studio_user, studio) -> None:
    """A paste from the keyboard with the pointer off the canvas has nowhere to land."""
    opened = await open_graph_editor(studio_user, studio)
    _node(opened)

    _send(studio_user, opened, SelectAll, Copy, _paste(opened, position=None))
    await eventually(lambda: _count(opened) == 2, timeout_s=0.5)
    assert _count(opened) == 1
    assert not opened.wrapper.state.get_errors(), "the paste is declined, not failed"


_EVERY_COMMAND = (
    Copy,
    Cut,
    Paste,
    Duplicate,
    Delete,
    Undo,
    Redo,
    SelectAll,
    Save,
    ToggleLock,
    ToggleStageView,
)
_LOOKING = {SelectAll, Save, ToggleLock, ToggleStageView}
"""What passes below level mode ``EDIT``: the toggles, selecting, which is looking, and Save, which checks
the tier itself."""


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("level", "locked", "drawn", "accepted"),
    [
        (AccessTier.EDIT, False, True, set(_EVERY_COMMAND)),
        (AccessTier.EDIT, True, True, _LOOKING),
        (AccessTier.VIEW, False, True, _LOOKING),
        (AccessTier.EDIT, False, False, _LOOKING),  # no level open before the first draw
    ],
)
async def test_the_editor_accepts_a_command_by_level_mode(
    studio_user, studio, tier, level, locked, drawn, accepted
) -> None:
    """The editor's own gate, after the wrapper's tier check (ADR 0050)."""
    tier(level)
    opened = await open_graph_editor(studio_user, studio, drawn=drawn)
    if locked:
        _send(studio_user, opened, ToggleLock)

    context = opened.session.context
    binding = opened.wrapper.editor_binding_id
    taken = {
        command
        for command in _EVERY_COMMAND
        if opened.editor.accepts_command(context, command(binding_id=binding))
    }
    assert taken == accepted


@pytest.mark.anyio
async def test_a_locked_level_refuses_edits_until_it_is_unlocked(studio_user, studio) -> None:
    opened = await open_graph_editor(studio_user, studio)
    _node(opened)

    _send(studio_user, opened, ToggleLock, SelectAll, Delete)
    await eventually(lambda: _count(opened) == 0, timeout_s=0.5)
    assert _count(opened) == 1, "a locked level keeps its nodes"

    _send(studio_user, opened, ToggleLock, Delete)  # the selection was kept while locked
    assert await eventually(lambda: _count(opened) == 0), "unlocked, Delete applies"


@pytest.mark.anyio
async def test_undo_and_redo_on_a_locked_level_change_nothing(studio_user, studio) -> None:
    opened = await open_graph_editor(studio_user, studio)
    _node(opened)
    _send(studio_user, opened, SelectAll, Delete)
    assert await eventually(lambda: _count(opened) == 0)

    _send(studio_user, opened, ToggleLock, Undo)
    await eventually(lambda: _count(opened) == 1, timeout_s=0.5)
    assert _count(opened) == 0, "locked, Undo keeps the deletion"

    _send(studio_user, opened, ToggleLock, Undo)
    assert await eventually(lambda: _count(opened) == 1), "unlocked, Undo applies"

    _send(studio_user, opened, ToggleLock, Redo)
    await eventually(lambda: _count(opened) == 0, timeout_s=0.5)
    assert _count(opened) == 1, "locked, Redo keeps the node"


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("level", "edits"), [(AccessTier.VIEW, False), (AccessTier.OPERATE, False), (AccessTier.EDIT, True)]
)
async def test_only_edit_access_changes_the_graph(studio_user, studio, tier, level, edits) -> None:
    tier(level)
    opened = await open_graph_editor(studio_user, studio)
    _node(opened)

    _send(studio_user, opened, SelectAll, Delete)
    await eventually(lambda: _count(opened) == 0, timeout_s=0.5 if not edits else 5.0)
    assert (_count(opened) == 0) is edits


def _lock_button(user: Any) -> Any:
    """The header's lock toggle: the one button showing a lock icon (the graph has no locked nodes)."""
    icons = {hui.icon.locked, hui.icon.unlocked}
    (button,) = [el for el in user.client.elements.values() if el.props.get("icon") in icons]
    return button


@pytest.mark.anyio
async def test_the_lock_button_shows_the_lock_of_the_level(studio_user, studio) -> None:
    opened = await open_graph_editor(studio_user, studio)
    button = _lock_button(studio_user)
    assert button.props["icon"] == hui.icon.unlocked

    _send(studio_user, opened, ToggleLock)
    assert await eventually(lambda: button.props["icon"] == hui.icon.locked)


@pytest.mark.anyio
@pytest.mark.parametrize(("level", "enabled"), [(AccessTier.OPERATE, False), (AccessTier.EDIT, True)])
async def test_the_lock_button_needs_edit_access(studio_user, studio, tier, level, enabled) -> None:
    """Below edit a principal can't unlock, so the button that would is disabled."""
    tier(level)
    await open_graph_editor(studio_user, studio)
    assert _lock_button(studio_user).enabled is enabled


async def _saved(user: Any, studio: Any, tmp_path: Path, name: str = "g.haywire") -> OpenGraph:
    """An editor over a graph saved to ``tmp_path``, with one node added since."""
    opened = await open_graph_editor(user, studio)
    opened.entry.save(save_as=tmp_path / name)
    _node(opened)
    assert await eventually(lambda: opened.entry.unsaved), "validation marks the edit unsaved"
    return opened


@pytest.mark.anyio
async def test_save_writes_the_document_even_on_a_locked_level(studio_user, studio, tmp_path) -> None:
    opened = await _saved(studio_user, studio, tmp_path)

    _send(studio_user, opened, ToggleLock, Save)
    assert await eventually(lambda: not opened.entry.unsaved)
    assert opened.entry.graph.node_wrappers.keys() <= set((tmp_path / "g.haywire").read_text().split('"'))


@pytest.mark.anyio
async def test_save_is_refused_below_edit(studio_user, studio, tmp_path, tier) -> None:
    opened = await _saved(studio_user, studio, tmp_path)
    tier(AccessTier.OPERATE)

    _send(studio_user, opened, Save)
    await eventually(lambda: not opened.entry.unsaved, timeout_s=0.5)
    assert opened.entry.unsaved


@pytest.mark.anyio
@pytest.mark.parametrize(("level", "saves"), [(AccessTier.EDIT, False), (AccessTier.ADMIN, True)])
async def test_saving_a_macro_needs_admin(studio_user, studio, tmp_path, tier, level, saves) -> None:
    """A macro document (``.hwm``) is a file in its library, and writing into a library needs admin."""
    opened = await _saved(studio_user, studio, tmp_path, name="gain.hwm")
    tier(level)

    _send(studio_user, opened, Save)
    await eventually(lambda: not opened.entry.unsaved, timeout_s=5.0 if saves else 0.5)
    assert (not opened.entry.unsaved) is saves


# The header's Undo, Redo and Save buttons call the editor directly, past the wrapper's tier check
# and ``accepts_command``: the editor's own checks are the only ones on this path. A button is
# hidden when it can't act, but a click sent before the page caught up still arrives.


def _header_button(user: Any, icon: str) -> Any:
    """The header button showing ``icon`` (``undo``, ``redo``, ``save``)."""
    (button,) = [el for el in user.client.elements.values() if el.props.get("icon") == icon]
    return button


def _click(user: Any, button: Any) -> None:
    """Click ``button`` as the browser does, shown or not: a click already sent still arrives."""
    UserInteraction(user, {button}, None).click()


@pytest.mark.anyio
async def test_the_undo_and_redo_buttons_walk_the_history(studio_user, studio) -> None:
    opened = await open_graph_editor(studio_user, studio)
    _node(opened)
    _send(studio_user, opened, SelectAll, Delete)
    assert await eventually(lambda: _count(opened) == 0)

    undo, redo = _header_button(studio_user, "undo"), _header_button(studio_user, "redo")

    assert await eventually(lambda: undo.enabled), "enabled once there is a step to undo"
    _click(studio_user, undo)
    assert await eventually(lambda: _count(opened) == 1)
    assert await eventually(lambda: redo.enabled)
    _click(studio_user, redo)
    assert await eventually(lambda: _count(opened) == 0)


@pytest.mark.anyio
async def test_a_locked_level_hides_undo_and_refuses_a_click_in_flight(studio_user, studio) -> None:
    opened = await open_graph_editor(studio_user, studio)
    _node(opened)
    _send(studio_user, opened, SelectAll, Delete)
    assert await eventually(lambda: _count(opened) == 0)
    undo = _header_button(studio_user, "undo")
    assert await eventually(lambda: undo.enabled), "a click would act: there is a step to undo"

    _send(studio_user, opened, ToggleLock)
    assert await eventually(lambda: not undo.visible)
    _click(studio_user, undo)
    await eventually(lambda: _count(opened) == 1, timeout_s=0.5)
    assert _count(opened) == 0


@pytest.mark.anyio
async def test_the_save_button_saves(studio_user, studio, tmp_path) -> None:
    opened = await _saved(studio_user, studio, tmp_path)
    save = _header_button(studio_user, "save")
    assert await eventually(lambda: save.visible), "shown while the document has unsaved edits"

    _click(studio_user, save)
    assert await eventually(lambda: not opened.entry.unsaved)


@pytest.mark.anyio
async def test_a_save_click_after_losing_edit_access_is_refused(studio_user, studio, tmp_path, tier) -> None:
    """Access is read live on every action, so a principal demoted with the page open can't save."""
    opened = await _saved(studio_user, studio, tmp_path)
    save = _header_button(studio_user, "save")
    assert await eventually(lambda: save.visible)

    tier(AccessTier.OPERATE)
    _click(studio_user, save)
    await eventually(lambda: not opened.entry.unsaved, timeout_s=0.5)
    assert opened.entry.unsaved
