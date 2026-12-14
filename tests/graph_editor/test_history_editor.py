"""The History editor: the active file's undo history, newest first, with who, where and the marker.

A real graph editor (``tests/graph_editor/real_editor.py``) and the session's real History editor in
the context slot beside it. Steps are recorded as the user and an agent record them: an edit from the
browser in a session signed in as ``alice``, a Farmhand call made as ``bot``. A test reads the rows the
History editor draws: each step's description and the line under it, which name facts the history
holds (who, the interior's name), never their wording.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from nicegui import ui
from nicegui.testing.user_interaction import UserInteraction

from haybale_graph_editor.editors.history_editor import HistoryEditor
from haybale_graph_editor.farmhands.editor_tools import GraphEditorAddNodeTool, GraphEditorUndoTool
from haywire.api.workbench import hui
from haywire.core.access import AccessTier, access_provider, set_access_provider
from haywire.core.farmhand.context import FarmhandContext
from haywire.ui.app.tab_slot import TabSlot
from haywire.ui.components.graph.event_definitions import UserRemoveEvent
from haywire.ui.editor.identity import SlotName
from haywire.ui.editor.registry import EditorRegistry
from tests.access_stubs import TierStub
from tests.graph_editor.real_editor import Inspector, OpenGraph, Studio, browser_sends, open_with_inspector
from tests.graph_editor.test_graph_editor_levels import _collapse, _enter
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


async def _opened(user: Any, studio: Studio, count: int = 3) -> tuple[OpenGraph, Inspector]:
    """``count`` nodes in a graph with nothing to undo, open in a session signed in as ``alice``."""
    studio.session.context.principal = "alice"
    opened, history = await open_with_inspector(user, studio, nodes=[_PRINT] * count, beside=HistoryEditor)
    return opened, history


def _remove(user: Any, opened: OpenGraph, node: str) -> None:
    """Remove ``node`` from the canvas on screen, as the browser asks: one step of ``alice``'s."""
    browser_sends(user, UserRemoveEvent(nodes=[node], edges=[]))
    opened.entry.editor.add_fence()  # the next step comes after the history's grouping window


async def _agent(tool: Any, opened: OpenGraph, *args: Any) -> None:
    """Call ``tool`` as the agent ``bot``, on ``opened``'s document."""
    await tool.run(FarmhandContext(principal="bot"), opened.entry.binding_id, *args)


def _rows(history: Inspector) -> list[Any]:
    """The step rows the History editor draws, top to bottom."""
    return [el for el in history.panel.descendants() if "cursor-pointer" in el.classes]


def _texts(row: Any) -> list[str]:
    """The texts of ``row``: its step's description, then the line under it."""
    return [el.text for el in row.descendants() if isinstance(el, ui.label)]


def _descriptions(history: Inspector) -> list[str]:
    return [_texts(row)[0] for row in _rows(history)]


def _marker(history: Inspector) -> Any:
    """The row of the undo marker, the one row the undo icon heads; ``None`` before it is drawn."""
    icons = [el for el in history.panel.descendants() if isinstance(el, ui.icon)]
    marks = [el for el in icons if el.props.get("name") == hui.icon.undo]
    slot = marks[0].parent_slot if len(marks) == 1 else None
    return slot.parent if slot is not None else None


def _marked_by(history: Inspector, who: str) -> bool:
    marker = _marker(history)
    return marker is not None and who in _texts(marker)[0]


def _order(history: Inspector) -> list[Any]:
    """The step rows and the marker's row, top to bottom."""
    marker = _marker(history)
    return [el for el in history.panel.descendants() if el is marker or "cursor-pointer" in el.classes]


def _recorded(opened: OpenGraph) -> list[str]:
    """The descriptions of the steps the document's history holds, oldest first."""
    return [
        entry.description
        for entry in opened.entry.editor.history_manager.snapshot()
        if entry.kind != "fence"
    ]


def test_a_viewer_is_offered_no_history(studio, tier):
    """The history names who did what to a file: it is an editor's view, not a viewer's."""
    registry = studio.library_service.injector.get(EditorRegistry)
    key = HistoryEditor.class_identity.registry_key
    tier(AccessTier.VIEW)

    assert TabSlot(studio.session, SlotName.CONTEXT, registry).add_binding(key, HistoryEditor) is None
    tier(AccessTier.EDIT)
    assert TabSlot(studio.session, SlotName.CONTEXT, registry).add_binding(key, HistoryEditor) is not None


async def test_steps_list_newest_first_naming_who_recorded_each(studio_user, studio):
    opened, history = await _opened(studio_user, studio)
    _remove(studio_user, opened, opened.nodes[0])
    await _agent(GraphEditorAddNodeTool(), opened, _PRINT)

    assert await eventually(lambda: len(_rows(history)) == 2), "the History editor follows each step"
    assert _descriptions(history) == list(reversed(_recorded(opened)))
    agents, alices = (_texts(row)[1] for row in _rows(history))
    assert "bot" in agents
    assert "alice" not in agents
    assert "alice" in alices


async def test_a_step_in_a_group_names_the_group_and_belongs_to_the_document(studio_user, studio):
    """The interior on screen shows its file's history, the Group's name under its own steps."""
    opened, history = await _opened(studio_user, studio)
    _remove(studio_user, opened, opened.nodes[0])
    card = _collapse(studio_user, opened, opened.nodes[1], label="Mixer")
    _enter(studio_user, card)
    inside = opened.nodes[1]  # a collapse keeps the node's id inside the Group
    assert card.node.resolve_definition().get_node_wrapper(inside) is not None

    _remove(studio_user, opened, inside)

    assert await eventually(lambda: _descriptions(history) == list(reversed(_recorded(opened))))
    newest, *older = _rows(history)
    assert "Mixer" in _texts(newest)[1]
    assert not any("Mixer" in _texts(row)[1] for row in older[-1:]), "the document's own step names no Group"
    headers = [el.text for el in history.panel.descendants() if isinstance(el, ui.label)]
    assert any(opened.entry.display_name in text for text in headers), "the header names the document"


async def test_the_marker_sits_below_the_redo_branch_and_names_who_last_moved_it(studio_user, studio):
    opened, history = await _opened(studio_user, studio)
    _remove(studio_user, opened, opened.nodes[0])
    _remove(studio_user, opened, opened.nodes[1])

    await _agent(GraphEditorUndoTool(), opened)

    assert await eventually(lambda: _marked_by(history, "bot"))
    undone, done = _rows(history)
    assert _order(history) == [undone, _marker(history), done]
    assert "opacity-50" in undone.classes, "a step Redo would apply again is dimmed"
    assert "opacity-50" not in done.classes


async def test_a_click_on_a_row_shows_the_steps_details(studio_user, studio):
    opened, history = await _opened(studio_user, studio)
    await _agent(GraphEditorAddNodeTool(), opened, _PRINT)
    assert await eventually(lambda: len(_rows(history)) == 1)
    (step,) = [e for e in opened.entry.editor.history_manager.snapshot() if e.kind != "fence"]
    assert step.origin is not None
    shown = [el.text for el in history.panel.descendants() if isinstance(el, ui.label)]
    assert step.action_type not in shown

    UserInteraction(studio_user, {_rows(history)[0]}, None).click()

    shown = [el.text for el in history.panel.descendants() if isinstance(el, ui.label)]
    assert step.action_type in shown
    assert step.origin.via in shown


def _tagged(row: Any) -> bool:
    """Whether ``row`` carries a tag: a step still waiting in the grouping window."""
    return any(isinstance(el, ui.badge) for el in row.descendants())


async def test_grouping_window_steps_are_tagged_and_close_into_a_group_that_opens(studio_user, studio):
    opened, history = await _opened(studio_user, studio)
    browser_sends(studio_user, UserRemoveEvent(nodes=[opened.nodes[0]], edges=[]))
    browser_sends(studio_user, UserRemoveEvent(nodes=[opened.nodes[1]], edges=[]))
    first, second = _recorded(opened)
    assert await eventually(lambda: len(_rows(history)) == 2)
    assert all(_tagged(row) for row in _rows(history))

    opened.entry.editor.add_fence()  # the window closes: the two steps are one

    assert await eventually(lambda: len(_rows(history)) == 1)
    (group,) = _rows(history)
    assert not _tagged(group)
    assert [el for el in history.panel.descendants() if isinstance(el, ui.separator)], "the fence is drawn"
    UserInteraction(studio_user, {group}, None).click()
    assert _descriptions(history)[1:] == [first, second], "the group opens to its steps, in order"
