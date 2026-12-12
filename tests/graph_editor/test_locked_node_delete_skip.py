"""Delete skips locked nodes, and SAYS it did.

Partial success is the rule shared with drag: a locked node in the selection
does not veto the whole operation — the rest goes through. The difference is
that delete reports the skip. A silent skip in a fifty-node delete is the
failure mode where the user assumes it worked and finds out much later; the
drag case needs no toast because the node visibly staying put is the feedback.

Only the NODE is protected. Its edges are not: an edge belongs to two nodes, so
letting one veto operations on its neighbour would surprise in the other
direction.

The delete comes from the browser (``UserRemoveEvent``) to a real editor
(``tests/graph_editor/real_editor.py``) on a graph saved with nodes locked; the
notification is read for its counts, never its wording.
"""

from __future__ import annotations

import re
from typing import Any

import pytest

from haywire.ui.components.graph.event_definitions import UserRemoveEvent
from tests.graph_editor.real_editor import OpenGraph, browser_sends, open_graph_editor

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_ADD = "haybale-testing:node:AddFloatProbeNode"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


async def _opened(user: Any, studio: Any, *locked: int) -> OpenGraph:
    """Three nodes in a chain, those at ``locked`` locked, as a graph saved that way."""

    def prepare(entry: Any) -> None:
        wrappers = list(entry.graph.node_wrappers.values())
        a, b, c = (w.node_id for w in wrappers)
        assert entry.editor.create_edge(a, "result", b, "value_a")
        assert entry.editor.create_edge(b, "result", c, "value_a")
        for i in locked:
            wrappers[i].node.props.locked = True

    opened = await open_graph_editor(user, studio, nodes=[_ADD] * 3, prepare=prepare)
    opened.entry.editor.history_manager.clear()  # as opened from its file: nothing to undo
    return opened


def _nodes(opened: OpenGraph) -> set[str]:
    return set(opened.entry.graph.node_wrappers)


def _edges(opened: OpenGraph) -> set[str]:
    return set(opened.entry.graph.edge_wrappers)


def _counts(user: Any) -> list[str]:
    """The numbers in the one notification the delete gave."""
    (told,) = user.notify.messages
    return re.findall(r"\d+", told)


async def test_an_unlocked_selection_is_deleted_whole(studio_user, studio):
    opened = await _opened(studio_user, studio)
    a, b, c = opened.nodes

    browser_sends(studio_user, UserRemoveEvent(nodes=[a, b], edges=[]))

    assert _nodes(opened) == {c}


async def test_a_locked_node_stays_the_rest_goes_and_the_skip_is_reported(studio_user, studio):
    """The rule: partial success, not a veto; and a skip the user is told of."""
    opened = await _opened(studio_user, studio, 1)
    a, b, c = opened.nodes

    browser_sends(studio_user, UserRemoveEvent(nodes=[a, b, c], edges=[]))

    assert _nodes(opened) == {b}
    assert "1" in _counts(studio_user), "the one locked node skipped"


async def test_an_all_locked_selection_deletes_nothing_and_says_so(studio_user, studio):
    opened = await _opened(studio_user, studio, 0, 1)
    a, b, _c = opened.nodes
    edges = _edges(opened)

    browser_sends(studio_user, UserRemoveEvent(nodes=[a, b], edges=[]))

    assert _nodes(opened) == set(opened.nodes)
    assert _edges(opened) == edges
    assert _counts(studio_user) == ["2"], "the two locked nodes"
    assert not opened.entry.editor.can_undo()


async def test_a_locked_nodes_edges_are_still_deleted(studio_user, studio):
    """Lock covers the node's own geometry and existence, not its wiring."""
    opened = await _opened(studio_user, studio, 1)
    _a, b, _c = opened.nodes

    browser_sends(studio_user, UserRemoveEvent(nodes=[b], edges=sorted(_edges(opened))))

    assert _nodes(opened) == set(opened.nodes)
    assert _edges(opened) == set()
