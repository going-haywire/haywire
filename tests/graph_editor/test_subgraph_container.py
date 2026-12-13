"""A Group open as a level belongs to the document's file: the session names that file inside it.

The level's container (``SubgraphContainer``) answers ``path`` with its host's, so whichever level is
on screen, ``EditState.active_graph_path`` is the document's file. The haystack records that path as
the active graph when it is saved (``HaystackEditor``), so a haystack saved from inside a Group
reopens on its document.

A real graph editor (``tests/graph_editor/real_editor.py``) holds a saved document; a Group is made
and entered as the canvas asks (``test_graph_editor_levels.py``). The rest of what the container
delegates is checked where the user meets it, in the levels file: each level's name on its tab
(``test_a_group_inside_a_group_opens_a_level_below_it``), Undo inside a Group walking the document's
history (``test_undo_and_redo_inside_a_group_walk_the_documents_history``), Save inside a Group
writing the document (``test_saving_inside_a_group_writes_the_document``).
"""

from __future__ import annotations

import pytest

from haybale_graph_editor.states.edit_state import EditState
from tests.graph_editor.real_editor import level_bar, open_graph_editor
from tests.graph_editor.test_graph_editor_levels import _collapse, _enter, _interior

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_PRINT = "haybale-testing:node:PrintProbeNode"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.mark.parametrize("depth", [1, 2], ids=["group", "group-in-a-group"])
async def test_inside_a_group_the_session_names_the_documents_file(studio_user, studio, tmp_path, depth):
    opened = await open_graph_editor(studio_user, studio, nodes=[_PRINT, _PRINT])
    path = tmp_path / "doc.haywire"
    opened.entry.save(save_as=path)
    inside = opened.nodes[0]

    for level in range(depth):
        card = _collapse(studio_user, opened, inside, label=f"Level {level}")
        _enter(studio_user, card)

    edit = opened.session.context.data[EditState]
    assert level_bar(studio_user).shown == f"Level {depth - 1}"
    assert edit.active_graph is _interior(card)
    assert edit.active_graph_path == path

