"""A graph editor's tab, shown, claims the session for its document; a tab whose document is gone closes.

The panels (Properties, minimap, execution controls) read the session's ``EditState``: the
graph on screen and its file. A real edit slot (``tests/graph_editor/real_editor.py``) holds two
documents as tabs, the first shown; a test clicks the other tab and reads the session and what it
was told. That a claim already held tells nothing is ``test_graph_editor_session_claim.py``'s
(``test_a_gesture_on_the_canvas_holding_the_session_tells_no_move``).
"""

from __future__ import annotations

from typing import Any

import pytest

from haybale_graph_editor.states.edit_state import EditState
from haybale_graph_editor.states.graph_app_state import GraphAppState
from haywire.core.signals import ActiveGraphMoved, GraphDataMutated
from tests.graph_editor.real_editor import open_graph_tabs
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_PRINT = "haybale-testing:node:PrintProbeNode"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _heard(session: Any, signal_type: type) -> list[Any]:
    heard: list[Any] = []
    session.subscribe(signal_type, heard.append)
    return heard


async def test_showing_a_tab_points_the_session_at_its_document(studio_user, studio, tmp_path):
    tabs = await open_graph_tabs(studio_user, studio, [[_PRINT], [_PRINT]])
    shown, other = tabs.graphs
    other.entry.save(save_as=tmp_path / "other.haywire")
    edit = studio.session.context.data[EditState]
    assert edit.active_graph is shown.entry.graph
    moved = _heard(studio.session, ActiveGraphMoved)

    tabs.focus(studio_user, other)

    assert await eventually(lambda: edit.active_graph is other.entry.graph)
    assert edit.active_graph_path == tmp_path / "other.haywire"
    assert len(moved) == 1, "the panels are told once"


async def test_showing_a_tab_whose_document_is_gone_closes_it(studio_user, studio):
    """The document left the registry before its tab was ever shown: the tab has nothing to draw."""
    tabs = await open_graph_tabs(studio_user, studio, [[_PRINT], [_PRINT]])
    shown, gone = tabs.graphs
    studio.session.context.app_data[GraphAppState].unregister(gone.entry.binding_id)
    assert tabs.is_open(studio_user, gone), "a tab never shown has no editor to notice"

    tabs.focus(studio_user, gone)

    assert await eventually(lambda: not tabs.is_open(studio_user, gone))
    assert studio.session.context.data[EditState].active_graph is shown.entry.graph


async def test_a_drawn_tab_closes_once_its_document_is_gone(studio_user, studio):
    """The document goes as the haystack removes one: out of the registry, then ``GraphDataMutated``."""
    tabs = await open_graph_tabs(studio_user, studio, [[_PRINT], [_PRINT]])
    shown, gone = tabs.graphs
    tabs.focus(studio_user, gone)
    edit = studio.session.context.data[EditState]
    assert await eventually(lambda: edit.active_graph is gone.entry.graph)
    tabs.focus(studio_user, shown)
    assert await eventually(lambda: edit.active_graph is shown.entry.graph)

    studio.session.context.app_data[GraphAppState].unregister(gone.entry.binding_id)
    studio.session.publish(GraphDataMutated())

    assert await eventually(lambda: not tabs.is_open(studio_user, gone))
