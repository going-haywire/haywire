"""The graph editor's lock: per level, per session, and only an edit session lifts it.

A real editor over a real haystack graph (``tests/graph_editor/real_editor.py``). A test locks
as the shell does, with the ``ToggleLock`` command, and reads the level's mode where the session
and the browser read it: ``SessionContext.level_mode`` and the canvas's ``levelMode`` prop. What
a lock refuses, gesture by gesture and command by command, is in ``test_canvas_event_gating.py``
and ``test_graph_editor_commands_real.py``.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

from haybale_graph_editor.states.edit_state import EditState
from haywire.core.access import AccessTier, LevelMode, access_provider, set_access_provider
from haywire.core.signals import ActiveGraphMoved, SubgraphNavigation, ToggleLock
from haywire.ui.components.graph.event_definitions import (
    CollapseToGroupEvent,
    EnterGroupEvent,
)
from tests.access_stubs import TierStub
from tests.graph_editor.real_editor import (
    OpenGraph,
    browser_sends,
    canvas_of,
    level_bar,
    open_graph_editor,
    open_in_two_sessions,
)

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


def _lock(user: Any, opened: OpenGraph) -> None:
    """Toggle the lock of the level on screen, as the shell's lock command does."""
    with user:
        opened.session.publish(ToggleLock(binding_id=opened.wrapper.editor_binding_id))


def _mode(opened: OpenGraph) -> LevelMode:
    return opened.session.context.level_mode


def _route(opened: OpenGraph) -> Any:
    """The edit route of the level on screen, as the session's panels hold it; its mode is read live."""
    return opened.session.context.data[EditState].active_route


def _saved_locked(entry: Any) -> None:
    entry.graph.props.open_locked = True


async def test_a_graph_saved_locked_opens_locked(studio_user, studio) -> None:
    opened = await open_graph_editor(studio_user, studio, prepare=_saved_locked)

    assert _mode(opened) is LevelMode.OPERATE
    assert canvas_of(studio_user).props["levelMode"] == LevelMode.OPERATE.value


async def test_locking_tells_the_session_each_time(studio_user, studio) -> None:
    """The panels that edit (properties, the node library) read the mode from the session."""
    opened = await open_graph_editor(studio_user, studio)
    moved: list[Any] = []
    opened.session.subscribe(ActiveGraphMoved, moved.append)

    _lock(studio_user, opened)
    assert _mode(opened) is LevelMode.OPERATE
    assert len(moved) == 1

    _lock(studio_user, opened)
    assert _mode(opened) is LevelMode.EDIT
    assert len(moved) == 2


async def test_the_sessions_route_follows_the_lock(studio_user, studio) -> None:
    """The route a panel edits through stops handing out the editor once the level is locked."""
    opened = await open_graph_editor(studio_user, studio)
    route = _route(opened)

    _lock(studio_user, opened)

    assert route.mode() is LevelMode.OPERATE
    assert route.editor() is None


async def test_a_lock_is_the_levels_own(studio_user, studio) -> None:
    """Locking the document leaves a Group in it unlocked, and the document stays locked."""
    opened = await open_graph_editor(studio_user, studio, nodes=[_PRINT])
    browser_sends(studio_user, CollapseToGroupEvent(node_ids=[opened.nodes[0]]))
    card = opened.session.context.data[EditState].active_node
    _lock(studio_user, opened)

    browser_sends(studio_user, EnterGroupEvent(node_id=card.node_id))
    assert _mode(opened) is LevelMode.EDIT

    level_bar(studio_user).click(studio_user, opened.entry.display_name)
    assert _mode(opened) is LevelMode.OPERATE


async def test_the_lock_command_below_edit_unlocks_nothing(studio_user, studio, tier) -> None:
    """Refused, not deferred: given edit later, the session still finds the level locked."""
    opened = await open_graph_editor(studio_user, studio, prepare=_saved_locked)
    tier(AccessTier.OPERATE)
    _lock(studio_user, opened)

    tier(AccessTier.EDIT)

    assert _route(opened).mode() is LevelMode.OPERATE


async def test_entering_a_group_to_unlock_it_below_edit_leaves_it_locked(studio_user, studio, tier) -> None:
    """The navigation that follows Edit Instance asks to unlock; whoever sends it, the tier decides."""
    opened = await open_graph_editor(studio_user, studio, nodes=[_PRINT])
    browser_sends(studio_user, CollapseToGroupEvent(node_ids=[opened.nodes[0]]))
    card = opened.session.context.data[EditState].active_node
    card.node.resolve_definition().props.open_locked = True
    tier(AccessTier.OPERATE)

    with studio_user:
        opened.session.publish(
            SubgraphNavigation(graph_id=opened.entry.graph.graph_id, node_id=card.node_id, unlocked=True)
        )

    assert opened.session.context.data[EditState].active_graph is card.node.resolve_definition()  # entered
    tier(AccessTier.EDIT)
    assert _route(opened).mode() is LevelMode.OPERATE


async def test_each_session_keeps_its_own_lock(studio_user, studio) -> None:
    """Two windows on one graph: locking in one leaves the other free to edit."""
    mine, theirs = await open_in_two_sessions(studio_user, studio)

    _lock(studio_user, mine)

    assert _mode(mine) is LevelMode.OPERATE
    assert _mode(theirs) is LevelMode.EDIT
    assert canvas_of(studio_user, theirs).props["levelMode"] == LevelMode.EDIT.value
