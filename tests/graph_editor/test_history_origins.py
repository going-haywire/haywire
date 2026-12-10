"""Who the graph editor credits steps to, and the bridge from a file's history to ``GraphHistoryChanged``."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from haybale_graph_editor.farmhands.editor_tools import GraphEditorAddNodeTool
from haybale_graph_editor.protocols import GraphContainer
from haybale_graph_editor.states.graph_app_state import GraphAppState
from haybale_haystack.states.haystack_state import HaystackState
from haywire.core.farmhand.context import FarmhandContext
from haywire.core.signals import GraphHistoryChanged
from haywire.core.undo.origin import StepOrigin
from haywire.ui.components.graph.event_definitions import UserRemoveEvent
from tests.graph_editor.real_editor import OpenGraph, Studio, browser_sends, open_graph_editor
from tests.graph_editor.test_graph_editor_placement_levels import _undo
from tests.ui.user_wait import eventually

_PRINT = "haybale-testing:node:PrintProbeNode"


@pytest.mark.unit
def test_a_session_origin_shortens_the_session_id():
    assert StepOrigin.of_session("alice", "3f2a9b1c") == StepOrigin("alice", "3f2a", "canvas")
    assert StepOrigin.of_session(None, "") == StepOrigin(None, None, "canvas")


# ---------------------------------------------------------------------------
# Origins
# ---------------------------------------------------------------------------


async def _signed_in(user: Any, studio: Studio, principal: str) -> OpenGraph:
    """An editor drawn in a session signed in as ``principal``, as the studio's page handler sets it."""
    studio.session.context.principal = principal
    return await open_graph_editor(user, studio, nodes=[_PRINT, _PRINT])


def _session_origin(opened: OpenGraph) -> StepOrigin:
    context = opened.session.context
    return StepOrigin.of_session(context.principal, context.session_id)


@pytest.mark.integration
@pytest.mark.anyio
async def test_a_canvas_edit_is_credited_to_the_session(studio_user, studio):
    opened = await _signed_in(studio_user, studio, "alice")

    browser_sends(studio_user, UserRemoveEvent(nodes=[opened.nodes[0]], edges=[]))

    assert await eventually(lambda: opened.entry.editor.history_manager.snapshot())
    assert opened.entry.editor.history_manager.snapshot()[-1].origin == _session_origin(opened)


@pytest.mark.integration
@pytest.mark.anyio
async def test_an_undo_from_the_canvas_is_credited_to_the_session(studio_user, studio):
    opened = await _signed_in(studio_user, studio, "alice")
    browser_sends(studio_user, UserRemoveEvent(nodes=[opened.nodes[0]], edges=[]))
    await eventually(lambda: opened.entry.editor.history_manager.can_undo())

    _undo(studio_user, opened)

    move = opened.entry.editor.history_manager.last_move()
    assert move is not None
    assert move.origin == _session_origin(opened)


@pytest.mark.integration
@pytest.mark.anyio
async def test_a_farmhand_edit_is_credited_to_the_calling_principal(studio):
    entry = studio.session.context.app_data[HaystackState].create_new()

    await GraphEditorAddNodeTool().run(FarmhandContext(principal="agent"), entry.binding_id, _PRINT)

    assert entry.editor.history_manager.snapshot()[-1].origin == StepOrigin("agent", None, "farmhand")


# ---------------------------------------------------------------------------
# GraphAppState bridge
# ---------------------------------------------------------------------------


def _heard(studio: Studio) -> list[Any]:
    heard: list[Any] = []
    studio.session.subscribe(GraphHistoryChanged, heard.append)
    return heard


async def _only_the_marker_is_heard(heard: list[Any], marker: Any) -> None:
    """Change ``marker``'s history, which is listened to, and wait for it.

    Signals reach the loop in the order they were sent, so a change sent before the marker's
    would be heard first: one signal heard means the earlier change published nothing.
    """
    marker.editor.history_manager.add_fence()
    assert await eventually(lambda: heard)
    assert len(heard) == 1


@pytest.mark.integration
@pytest.mark.anyio
async def test_a_change_to_an_open_file_history_is_heard(studio_user, studio):
    await open_graph_editor(studio_user, studio)  # the page's loop carries the signal
    entry = studio.session.context.app_data[HaystackState].create_new()
    heard = _heard(studio)

    entry.editor.history_manager.add_fence()

    assert await eventually(lambda: heard)


@pytest.mark.integration
@pytest.mark.anyio
async def test_a_closed_file_history_is_no_longer_heard(studio_user, studio):
    opened = await open_graph_editor(studio_user, studio)
    haystack = studio.session.context.app_data[HaystackState]
    closed = haystack.create_new()
    haystack.remove_entry(closed)
    heard = _heard(studio)

    closed.editor.history_manager.add_fence()

    await _only_the_marker_is_heard(heard, opened.entry)


class _OtherSource(GraphContainer):
    """A graph from a source library of the test's own, registered under a binding already taken."""

    def __init__(self, binding_id: str, editor: Any) -> None:
        self._binding_id = binding_id
        self.editor = editor
        self.path: Path | None = None
        self.unsaved = False

    @property
    def binding_id(self) -> str:
        return self._binding_id

    @property
    def display_name(self) -> str:
        return self._binding_id

    def save(self, save_as: Path | None = None) -> str | None:
        return None


@pytest.mark.integration
@pytest.mark.anyio
async def test_a_graph_replaced_under_its_binding_is_no_longer_heard(studio_user, studio):
    opened = await open_graph_editor(studio_user, studio)
    haystack = studio.session.context.app_data[HaystackState]
    replaced, other = haystack.create_new(), haystack.create_new()
    studio.session.context.app_data[GraphAppState].register(_OtherSource(replaced.binding_id, other.editor))
    heard = _heard(studio)

    replaced.editor.history_manager.add_fence()

    await _only_the_marker_is_heard(heard, opened.entry)
