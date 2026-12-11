"""The graph editor's header follows an edit made anywhere, and its tab a save-as made elsewhere.

The header's Undo and Redo, the unsaved dot and the tab's marker are read from the document. An
edit announces itself with ``GraphDataMutated``, to every editor of every session; the editor used
to hear nothing, so its header stayed stale until the next draw. A save-as made outside the editor
(the haystack's row) moves the document to a new key, which the tab must follow.

A real graph editor (``tests/graph_editor/real_editor.py``) is drawn on a page; an edit comes from
the browser, a save-as from the haystack. Each test reads the header's buttons, the canvas on
screen, or the tab.
"""

from __future__ import annotations

from typing import Any

import pytest

from haywire.ui.components.graph.event_definitions import UserRemoveEvent
from tests.graph_editor.real_editor import (
    GraphTabs,
    OpenGraph,
    browser_sends,
    canvas_of,
    open_graph_tabs,
    open_in_two_sessions,
)
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_PRINT = "haybale-testing:node:PrintProbeNode"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _undo(opened: OpenGraph) -> Any:
    """The header's Undo of ``opened``'s editor."""
    (button,) = [el for el in opened.panel.descendants() if el.props.get("icon") == "undo"]
    return button


def _binding(opened: OpenGraph) -> str | None:
    """The key of the document ``opened``'s tab is bound to."""
    _editor, binding = opened.wrapper.split_id(opened.wrapper.editor_binding_id)
    return binding


async def _unsaved(opened: OpenGraph) -> None:
    """Wait for the nodes' first validation to mark the document unsaved, as on a graph's first look.

    From then on an edit changes nothing about the document being unsaved, so only
    ``GraphDataMutated`` tells the header about it.
    """
    assert await eventually(lambda: opened.entry.unsaved)
    opened.entry.editor.history_manager.clear()


async def test_an_edit_in_one_window_enables_undo_in_the_other(studio_user, studio):
    here, there = await open_in_two_sessions(studio_user, studio, nodes=[_PRINT, _PRINT])
    await _unsaved(here)
    assert await eventually(lambda: not _undo(there).enabled), "nothing to undo yet"

    browser_sends(studio_user, UserRemoveEvent(nodes=[here.nodes[0]], edges=[]), here)

    assert await eventually(lambda: len(here.entry.graph.node_wrappers) == 1)
    assert await eventually(lambda: _undo(there).enabled)


async def test_an_edit_keeps_the_canvas_on_screen(studio_user, studio):
    """The header is refreshed, not the editor redrawn: a new canvas would lose zoom, pan and selection.

    The editor is a tab of a real slot, which is what redraws an editor.
    """
    (opened,) = (await open_graph_tabs(studio_user, studio, [[_PRINT, _PRINT]])).graphs
    await _unsaved(opened)
    canvas = canvas_of(studio_user)

    browser_sends(studio_user, UserRemoveEvent(nodes=[opened.nodes[0]], edges=[]))

    assert await eventually(lambda: _undo(opened).enabled)
    assert canvas_of(studio_user) is canvas


async def test_a_save_as_from_the_haystack_keeps_the_tab_on_its_document(studio_user, studio, tmp_path):
    """The save-as moves the never-saved document to the key of its new path, which the tab follows.

    A tab left on the old key no longer finds its document, and closes at the next header refresh.
    """
    tabs: GraphTabs = await open_graph_tabs(studio_user, studio, [[_PRINT]])
    (opened,) = tabs.graphs
    unsaved_key = opened.entry.binding_id
    assert tabs.label(studio_user, opened) != "renamed"
    path = tmp_path / "renamed.haywire"

    opened.entry.save(save_as=path)

    assert opened.entry.binding_id == str(path) != unsaved_key
    assert await eventually(lambda: _binding(opened) == str(path))
    assert await eventually(lambda: tabs.label(studio_user, opened) == path.stem), "named by its file"
    browser_sends(studio_user, UserRemoveEvent(nodes=[opened.nodes[0]], edges=[]))
    assert await eventually(lambda: _undo(opened).enabled)
    assert tabs.is_open(studio_user, opened), "the header refresh finds the document"


async def test_a_tab_never_shown_hears_an_edit_and_stays_as_it_was(studio_user, studio):
    """``GraphDataMutated`` reaches every editor, a tab whose editor has drawn nothing yet too."""
    tabs = await open_graph_tabs(studio_user, studio, [[_PRINT, _PRINT], [_PRINT]])
    shown, hidden = tabs.graphs
    await _unsaved(shown)

    browser_sends(studio_user, UserRemoveEvent(nodes=[shown.nodes[0]], edges=[]))

    assert await eventually(lambda: _undo(shown).enabled)
    assert tabs.is_open(studio_user, hidden)
    assert not hidden.wrapper.state.get_errors()


@pytest.mark.xfail(
    strict=True,
    reason="pass 3b finding: a tab never shown keeps the old key, and closes when it is first clicked",
)
async def test_a_tab_never_shown_follows_a_save_as_of_its_document(studio_user, studio, tmp_path):
    """A tab not shown yet has drawn nothing, so it has no document of its own to match the new key by.

    It keeps the key the save-as replaced; clicking it finds no document there and closes the tab.
    """
    tabs = await open_graph_tabs(studio_user, studio, [[_PRINT], [_PRINT]])
    _shown, hidden = tabs.graphs
    path = tmp_path / "renamed.haywire"

    hidden.entry.save(save_as=path)
    tabs.focus(studio_user, hidden)

    assert await eventually(lambda: _binding(hidden) == str(path))
    assert tabs.is_open(studio_user, hidden)
    assert canvas_of(studio_user, hidden) is not None
