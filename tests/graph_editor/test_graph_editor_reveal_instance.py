"""A graph editor answering a reveal: the node or edge it names is shown and selected.

A real graph editor (``tests/graph_editor/real_editor.py``) hears ``RevealGraphInstance`` on its
session, as a search result or a problem's link publishes it. It answers for every level it has
open, and opens the levels down to a Group of its document that has none yet. A tab the haystack
opened for a reveal finds it waiting in ``EditState.pending_reveal`` when it first draws. A test
reads the session's selection, the level bar, the ``Reveal`` that brings the tab forward and what
the server asked the browser to do.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

from haybale_graph_editor.states.edit_state import EditState
from haywire.core.access import AccessTier, access_provider, set_access_provider
from haywire.core.signals import Reveal, RevealGraphInstance
from tests.access_stubs import TierStub
from tests.graph_editor.real_editor import (
    OpenGraph,
    canvas_of,
    level_bar,
    open_graph_editor,
    open_graph_tabs,
    open_side_by_side,
    record_browser,
)
from tests.graph_editor.test_graph_editor_levels import (
    _collapse,
    _in_group,
    _interior,
)
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_PRINT = "haybale-testing:node:PrintProbeNode"
_CARD = "haywire-core:node:GraphNode"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def tier() -> Iterator[Any]:
    """Set the principal's tier for the rest of the test: ``tier(AccessTier.VIEW)``; restored after."""
    previous = access_provider()
    yield lambda t: set_access_provider(TierStub(lambda _name: t))
    set_access_provider(previous)


def _reveal(user: Any, opened: OpenGraph, **named: Any) -> None:
    """Publish a reveal on the session, as a search result or a problem's link does."""
    with user:
        opened.session.publish(RevealGraphInstance(**named))


def _edit(opened: OpenGraph) -> Any:
    return opened.session.context.data[EditState]


def _active(opened: OpenGraph) -> tuple[str | None, str | None]:
    """The ids of the session's active node and active edge."""
    edit = _edit(opened)
    node = edit.active_node.node_id if edit.active_node is not None else None
    edge = edit.active_edge.edge_id if edit.active_edge is not None else None
    return node, edge


def _heard(opened: OpenGraph) -> list[Any]:
    """Each ``Reveal`` the session hears from now on: the shell brings its editor's tab forward."""
    heard: list[Any] = []
    opened.session.subscribe(Reveal, heard.append)
    return heard


def _centred(sent: Any) -> bool:
    """Whether the server asked the browser to pan a canvas onto a point."""
    return any(method == "centerOn" for _element, method, _args in sent.calls)


def _linked(entry: Any) -> None:
    """A ``prepare`` linking the first node's ``done`` to the second's ``exec``."""
    first, second = entry.graph.node_wrappers
    assert entry.editor.create_edge(first, "done", second, "exec")


# ---------------------------------------------------------------------------
# the document on screen
# ---------------------------------------------------------------------------


async def test_a_node_reveal_selects_the_node_brings_the_tab_forward_and_centres_on_it(studio_user, studio):
    opened = await open_graph_editor(studio_user, studio, nodes=[_PRINT, _PRINT])
    node = opened.nodes[1]
    heard = _heard(opened)
    sent = record_browser(studio_user)

    _reveal(studio_user, opened, graph_id=opened.entry.graph.graph_id, node_id=node)

    assert _active(opened) == (node, None)
    assert [r.binding_id for r in heard] == [opened.entry.binding_id]
    assert await eventually(lambda: _centred(sent))


async def test_an_edge_reveal_selects_the_edge_and_leaves_the_viewport(studio_user, studio):
    opened = await open_graph_editor(studio_user, studio, nodes=[_PRINT, _PRINT], prepare=_linked)
    (edge,) = opened.entry.graph.edge_wrappers
    heard = _heard(opened)
    sent = record_browser(studio_user)

    _reveal(studio_user, opened, graph_id=opened.entry.graph.graph_id, edge_id=edge)

    assert _active(opened) == (None, edge)
    assert len(heard) == 1
    await eventually(lambda: _centred(sent), timeout_s=0.5)
    assert not _centred(sent)


@pytest.mark.parametrize(
    "named",
    [
        {"node_id": "gone"},
        {"edge_id": "gone"},
        {},
        {"graph_id": "stranger", "node_id": "first"},
    ],
    ids=["a-node-gone", "an-edge-gone", "nothing-named", "a-graph-of-another-document"],
)
async def test_a_reveal_of_nothing_here_does_nothing(studio_user, studio, named):
    opened = await open_graph_editor(studio_user, studio, nodes=[_PRINT])
    named = {"graph_id": opened.entry.graph.graph_id, **named}
    if named.get("node_id") == "first":
        named["node_id"] = opened.nodes[0]
    heard = _heard(opened)

    _reveal(studio_user, opened, **named)

    assert heard == []
    assert _active(opened) == (None, None)
    assert level_bar(studio_user).tabs == [], "no level opened beside the document"


# ---------------------------------------------------------------------------
# Groups: open behind, not open yet
# ---------------------------------------------------------------------------


async def test_a_reveal_into_a_level_open_behind_switches_to_it(studio_user, studio):
    opened, _card, inside = await _in_group(studio_user, studio)
    level_bar(studio_user).click(studio_user, opened.entry.display_name)

    _reveal(studio_user, opened, graph_id=_interior(_card).graph_id, node_id=inside)

    bar = level_bar(studio_user)
    assert (bar.tabs, bar.shown) == ([opened.entry.display_name, "Filter"], "Filter")
    assert _active(opened) == (inside, None)


async def test_a_reveal_into_a_group_with_no_level_opens_one_and_selects_there(studio_user, studio):
    opened = await open_graph_editor(studio_user, studio, nodes=[_PRINT, _PRINT])
    inside = opened.nodes[0]
    card = _collapse(studio_user, opened, inside)

    _reveal(studio_user, opened, graph_id=_interior(card).graph_id, node_id=inside)

    bar = level_bar(studio_user)
    assert (bar.tabs, bar.shown) == ([opened.entry.display_name, "Filter"], "Filter")
    assert _edit(opened).active_graph is _interior(card)
    assert _active(opened) == (inside, None)


async def test_a_reveal_into_a_group_inside_a_group_opens_each_level_down_to_it(studio_user, studio):
    opened, card, inside = await _in_group(studio_user, studio)
    inner = _collapse(studio_user, opened, inside, label="Inner")
    level_bar(studio_user).click(studio_user, opened.entry.display_name)
    level_bar(studio_user).close(studio_user, "Filter")
    assert level_bar(studio_user).tabs == [], "no level opened beside the document"

    _reveal(studio_user, opened, graph_id=_interior(inner).graph_id, node_id=inside)

    bar = level_bar(studio_user)
    assert (bar.tabs, bar.shown) == ([opened.entry.display_name, "Filter", "Inner"], "Inner")
    assert _active(opened) == (inside, None)


async def test_a_reveal_below_an_open_group_keeps_its_level_and_opens_the_next(studio_user, studio):
    """The Group's level stays the one already open, with its canvas, and the level below opens."""
    opened, _card, inside = await _in_group(studio_user, studio)
    inner = _collapse(studio_user, opened, inside, label="Inner")
    canvas = canvas_of(studio_user)
    level_bar(studio_user).click(studio_user, opened.entry.display_name)

    _reveal(studio_user, opened, graph_id=_interior(inner).graph_id, node_id=inside)

    bar = level_bar(studio_user)
    assert (bar.tabs, bar.shown) == ([opened.entry.display_name, "Filter", "Inner"], "Inner")
    level_bar(studio_user).click(studio_user, "Filter")
    assert canvas_of(studio_user) is canvas


async def test_a_viewer_is_not_opened_a_level_by_a_reveal(studio_user, studio, tier):
    """Below edit, a level opens only for a Group the viewer enters (see the levels file)."""
    opened = await open_graph_editor(studio_user, studio, nodes=[_PRINT, _PRINT])
    inside = opened.nodes[0]
    card = _collapse(studio_user, opened, inside)
    tier(AccessTier.VIEW)

    _reveal(studio_user, opened, graph_id=_interior(card).graph_id, node_id=inside)

    assert level_bar(studio_user).tabs == [], "no level opened beside the document"
    assert _active(opened) != (inside, None)


# ---------------------------------------------------------------------------
# the session, held by another pane
# ---------------------------------------------------------------------------


async def test_a_reveal_in_the_pane_not_holding_the_session_moves_the_session_there(studio_user, studio):
    """The right pane is drawn last and holds the session; the reveal names the left one's node."""
    (left,), (right,) = (
        tabs.graphs for tabs in await open_side_by_side(studio_user, studio, [[_PRINT]], [[_PRINT]])
    )
    assert _edit(left).active_graph is right.entry.graph
    node = left.nodes[0]

    _reveal(studio_user, left, graph_id=left.entry.graph.graph_id, node_id=node)

    assert _edit(left).active_graph is left.entry.graph
    assert _active(left) == (node, None)


# ---------------------------------------------------------------------------
# a reveal waiting for its tab to draw
# ---------------------------------------------------------------------------


def _grouped(opened: OpenGraph) -> tuple[str, str]:
    """Collapse the first node of a document not drawn yet into a Group, as its file could hold one.

    Returns the Group's graph id and the id of the node inside it.
    """
    inside = opened.nodes[0]
    card_id, reason = opened.entry.editor.collapse_to_group(
        node_ids=[inside],
        card_registry_key=_CARD,
        input_registry_key="haywire-core:node:SubgraphInputNode",
        output_registry_key="haywire-core:node:SubgraphOutputNode",
        label="Filter",
    )
    assert card_id is not None, reason
    return _interior(opened.entry.graph.get_node_wrapper(card_id)).graph_id, inside


@pytest.mark.parametrize("where", ["the document", "a Group of it"])
async def test_a_tab_opened_for_a_reveal_carries_it_out_when_it_draws(studio_user, studio, where):
    tabs = await open_graph_tabs(studio_user, studio, [[_PRINT], [_PRINT, _PRINT]])
    shown, hidden = tabs.graphs
    if where == "the document":
        graph_id, node = hidden.entry.graph.graph_id, hidden.nodes[1]
    else:
        graph_id, node = _grouped(hidden)
    _edit(hidden).pending_reveal = RevealGraphInstance(graph_id=graph_id, node_id=node)

    tabs.focus(studio_user, hidden)

    assert await eventually(lambda: _active(hidden) == (node, None))
    assert _edit(hidden).pending_reveal is None
    assert _edit(hidden).active_graph.graph_id == graph_id
    assert level_bar(studio_user, hidden).shown == (None if where == "the document" else "Filter")


async def test_a_reveal_waiting_for_another_document_is_left_waiting(studio_user, studio):
    tabs = await open_graph_tabs(studio_user, studio, [[_PRINT], [_PRINT]])
    shown, hidden = tabs.graphs
    pending = RevealGraphInstance(graph_id="stranger", node_id=shown.nodes[0])
    _edit(hidden).pending_reveal = pending

    tabs.focus(studio_user, hidden)

    assert await eventually(lambda: _edit(hidden).active_graph is hidden.entry.graph)
    assert _edit(hidden).pending_reveal is pending
    assert _active(hidden) == (None, None)
