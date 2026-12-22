"""A reveal of a node in a graph whose tab is closed opens its document's tab, which selects the node.

``RevealGraphInstance`` names a graph by its id, as an error's "Reveal in Graph" or a search
result does; a graph editor answers it only for a graph it holds. When no tab holds it, the
Haystack editor finds the haystack document holding it, its own graph or a Group inside, and
opens that document's tab; the tab carries the reveal out when it first draws
(``EditState.pending_reveal``). The graph editor's own answer is tested in
``tests/graph_editor/test_graph_editor_reveal_instance.py``.

The studio's real shell (``real_shell.py``) holds the Haystack editor in its action slot; the
documents are the session's real haystack's.
"""

from __future__ import annotations

from typing import Any

import pytest

from haybale_graph_editor.editors.graph_editor import GraphEditor
from haybale_graph_editor.states.edit_state import EditState
from haywire.core.signals import RevealGraphInstance
from haywire.ui.editor.identity import SlotName
from tests.haystack.real_haystack import ADD, saved
from tests.studio.real_shell import binding, shown_in, tabs_in
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_CARD = "haywire-core:node:GraphNode"


def _active_node(studio: Any) -> str | None:
    node = studio.session.context.data[EditState].active_node
    return node.node_id if node is not None else None


def _reveal(user: Any, studio: Any, **named: Any) -> None:
    with user:
        studio.session.publish(RevealGraphInstance(**named))


def _grouped(entry: Any) -> tuple[str, str]:
    """Collapse the entry's first node into a Group, as its file could hold one.

    Returns the Group's graph id and the id of the node inside it.
    """
    (inside, *_rest) = entry.graph.node_wrappers
    card_id, reason = entry.editor.collapse_to_group(
        node_ids=[inside],
        card_registry_key=_CARD,
        input_registry_key="haywire-core:node:SubgraphInputNode",
        output_registry_key="haywire-core:node:SubgraphOutputNode",
        label="Filter",
    )
    assert card_id is not None, reason
    return entry.graph.get_node_wrapper(card_id).node.resolve_definition().graph_id, inside


@pytest.fixture
def documents(haystack, tmp_path) -> tuple[Any, Any]:
    """Two saved graphs of the haystack, ``a`` and ``b``, with two nodes each; no tab open on either."""
    return (
        saved(haystack, tmp_path / "graphs" / "a.haywire", [ADD, ADD]),
        saved(haystack, tmp_path / "graphs" / "b.haywire", [ADD, ADD]),
    )


@pytest.mark.parametrize("where", ["the document", "a Group of it"])
async def test_a_reveal_in_a_closed_document_opens_its_tab_and_selects_the_node(
    studio_user, studio, open_shell, documents, where
):
    _a, b = documents
    if where == "the document":
        graph_id, node = b.graph.graph_id, list(b.graph.node_wrappers)[1]
    else:
        graph_id, node = _grouped(b)
    await open_shell()
    assert tabs_in(studio_user, SlotName.EDIT) == []

    _reveal(studio_user, studio, graph_id=graph_id, node_id=node)

    assert await eventually(
        lambda: shown_in(studio_user, SlotName.EDIT) == binding(GraphEditor, b.binding_id)
    )
    assert tabs_in(studio_user, SlotName.EDIT) == [binding(GraphEditor, b.binding_id)]
    assert await eventually(lambda: _active_node(studio) == node)
    assert studio.session.context.data[EditState].pending_reveal is None


async def test_a_reveal_of_a_graph_no_document_holds_opens_nothing(
    studio_user, studio, open_shell, documents
):
    await open_shell()

    _reveal(studio_user, studio, graph_id="stranger", node_id="first")

    assert tabs_in(studio_user, SlotName.EDIT) == []
    assert studio.session.context.data[EditState].pending_reveal is None


async def test_a_reveal_in_a_document_already_open_selects_there_and_leaves_nothing_waiting(
    studio_user, studio, open_shell, documents
):
    """The open tab draws nothing new: a reveal left waiting would be carried out by the next tab drawn."""
    a, _b = documents
    first, second = a.graph.node_wrappers
    await open_shell()
    _reveal(studio_user, studio, graph_id=a.graph.graph_id, node_id=first)
    assert await eventually(lambda: _active_node(studio) == first)

    _reveal(studio_user, studio, graph_id=a.graph.graph_id, node_id=second)

    assert await eventually(lambda: _active_node(studio) == second)
    assert tabs_in(studio_user, SlotName.EDIT) == [binding(GraphEditor, a.binding_id)]
    assert studio.session.context.data[EditState].pending_reveal is None
