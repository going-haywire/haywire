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

from typing import Any

import pytest

from haybale_graph_editor.protocols import SubgraphContainer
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


# ---------------------------------------------------------------------------
# the rest of the container's contract, on real objects
#
# The editor saves, and reads the unsaved state of, the document at every level, and no
# registry holds a level's container; so nothing reaches these through the editor today. They
# are the ``GraphContainer`` contract a level's container keeps for whoever does.
# ---------------------------------------------------------------------------

_CARD = "haywire-core:node:GraphNode"
_INPUT = "haywire-core:node:SubgraphInputNode"
_OUTPUT = "haywire-core:node:SubgraphOutputNode"


def _group_in(container: Any) -> Any:
    """Collapse two new probes in ``container`` into a Group, and return the Group's definition."""
    a = container.editor.create_wrapper(_PRINT, position=(0.0, 0.0))
    b = container.editor.create_wrapper(_PRINT, position=(200.0, 0.0))
    card, refused = container.editor.collapse_to_group(
        node_ids=[a.node_id, b.node_id],
        card_registry_key=_CARD,
        input_registry_key=_INPUT,
        output_registry_key=_OUTPUT,
        label="Group",
    )
    assert card is not None, refused
    return container.editor.graph.get_node_wrapper(card).node.resolve_definition()


def _document(studio: Any) -> Any:
    """A new haystack document."""
    from haybale_haystack.states.haystack_state import HaystackState

    return studio.session.context.app_data[HaystackState].create_new()


def _groups(studio: Any) -> tuple[Any, SubgraphContainer, SubgraphContainer]:
    """A haystack document holding a Group holding a Group, and the containers over both."""
    entry = _document(studio)
    factory = studio.library_service.get_node_factory()
    outer = SubgraphContainer(entry, _group_in(entry), factory)
    inner = SubgraphContainer(outer, _group_in(outer), factory)
    return entry, outer, inner


def test_two_groups_in_one_document_have_keys_of_their_own(studio):
    """A Group's key names the Group, not only its document, or two Groups would share a binding."""
    entry = _document(studio)
    factory = studio.library_service.get_node_factory()
    first = SubgraphContainer(entry, _group_in(entry), factory)
    second = SubgraphContainer(entry, _group_in(entry), factory)

    assert first.binding_id != second.binding_id


def test_a_groups_key_follows_its_document_across_a_save_as(studio, tmp_path):
    """Each Group's key is its own and below its document's, so a save-as moves it with the file."""
    entry, outer, inner = _groups(studio)
    assert len({entry.binding_id, outer.binding_id, inner.binding_id}) == 3
    assert inner.binding_id.startswith(outer.binding_id)
    assert outer.binding_id.startswith(entry.binding_id)

    entry.save(save_as=tmp_path / "doc.haywire")

    assert inner.binding_id.startswith(outer.binding_id)
    assert outer.binding_id.startswith(str(tmp_path / "doc.haywire"))


def test_a_group_is_unsaved_when_its_document_is(studio, tmp_path):
    entry, _outer, inner = _groups(studio)
    assert inner.unsaved is entry.unsaved

    entry.save(save_as=tmp_path / "doc.haywire")

    assert inner.unsaved is entry.unsaved is False


def test_saving_a_group_saves_its_document_under_the_name_given(studio, tmp_path):
    entry, _outer, inner = _groups(studio)
    path = tmp_path / "doc.haywire"

    renamed = inner.save(save_as=path)

    assert path.is_file()
    assert entry.path == path
    assert renamed == entry.binding_id, "the document's new key, to re-derive the Group's from"
    assert inner.root_host is entry
