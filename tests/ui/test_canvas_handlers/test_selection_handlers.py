"""The canvas's selection and clipboard: what the browser selects, and what the clipboard verbs do with it.

The browser reports each selection, with the element the user clicked last as the active one; the
session takes it. Copy puts the selection in the session's clipboard and gives the browser the same
text for the OS clipboard; Paste takes the newer of the two; what a paste or a duplicate adds becomes
the selection. Select All takes every unlocked node the canvas shows. The keyboard verbs act only on
the selected elements of the graph they are addressed to.

A real graph editor (``tests/graph_editor/real_editor.py``) receives each selection from the
browser as the canvas sends it, and each command as the shell publishes it; the test reads the
session, the graph and what the server sent the browser.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from typing import Any

import pytest

from haybale_graph_editor.editors.graph_canvas.handlers.selection import DUPLICATE_OFFSET
from haybale_graph_editor.states.edit_state import EditState
from haywire.core.node.layout import PATCH
from haywire.core.signals import Copy, Cut, Delete, Duplicate, Paste, SelectAll, SelectionMoved
from haywire.ui.components.graph.event_definitions import SelectionChangedEvent, SyncSelectionsEvent
from tests.graph_editor.real_editor import (
    OpenGraph,
    browser_sends,
    open_graph_editor,
    open_side_by_side,
    record_browser,
)
from tests.graph_editor.test_graph_editor_views import _on_stage, _show

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_ADD = "haybale-testing:node:AddFloatProbeNode"  # inlets value_a, value_b; outlet result

#: The text the server gives the browser to put on the OS clipboard, JSON-encoded in the script.
_COPIED_TEXT = re.compile(r"const text = (\".*?(?<!\\)\");", re.S)


def _wired(entry: Any) -> None:
    """Three adders, the first feeding the second."""
    first, second, _third = entry.graph.node_wrappers
    assert entry.editor.create_edge(first, "result", second, "value_a")


async def _open(user: Any, studio: Any, **kwargs: Any) -> OpenGraph:
    opened = await open_graph_editor(user, studio, nodes=[_ADD, _ADD, _ADD], prepare=_wired, **kwargs)
    opened.entry.graph.force_validation()  # the studio's tick has run since the graph was made
    opened.entry.editor.add_fence()  # the user's first gesture comes later than the set-up
    return opened


def _edit(opened: OpenGraph) -> Any:
    return opened.session.context.data[EditState]


def _edge(opened: OpenGraph) -> str:
    (edge,) = opened.entry.graph.edge_wrappers
    return edge


def _select(
    user: Any, opened: OpenGraph, nodes: Sequence[str], edges: Sequence[str] = (), active: str = ""
) -> None:
    """Select as the browser reports it; ``active`` the node clicked last, if any."""
    browser_sends(
        user,
        SelectionChangedEvent(selectedNodes=list(nodes), selectedEdges=list(edges), activeNodeId=active),
        opened,
    )


def _send(user: Any, opened: OpenGraph, *commands: Any) -> None:
    """Publish each command, a class or an instance, addressed to ``opened``'s editor, as the shell does."""
    with user:
        for command in commands:
            if isinstance(command, type):
                command = command(binding_id=opened.wrapper.editor_binding_id)
            opened.session.publish(command)


def _paste(opened: OpenGraph, text: str = "", at: tuple[float, float] = (600.0, 500.0)) -> Paste:
    return Paste(binding_id=opened.wrapper.editor_binding_id, position=at, text=text)


def _heard(opened: OpenGraph) -> list[SelectionMoved]:
    heard: list[SelectionMoved] = []
    opened.session.subscribe(SelectionMoved, heard.append)
    return heard


def _copied_texts(user: Any) -> list[str]:
    """From now on, each text the server gives the browser to put on the OS clipboard."""
    client = user.client
    texts: list[str] = []
    send = client.run_javascript

    def run_javascript(code: str, *, timeout: float = 1.0) -> Any:
        if (match := _COPIED_TEXT.search(code)) is not None:
            texts.append(json.loads(match.group(1)))
        return send(code, timeout=timeout)

    client.run_javascript = run_javascript
    return texts


def _nodes(opened: OpenGraph) -> set[str]:
    return set(opened.entry.graph.node_wrappers)


# ---------------------------------------------------------------------------
# the selection the browser reports
# ---------------------------------------------------------------------------


async def test_a_selection_from_the_browser_becomes_the_sessions_and_replaces_the_last(studio_user, studio):
    opened = await _open(studio_user, studio)
    first, second, _third = opened.nodes
    heard = _heard(opened)

    _select(studio_user, opened, [first], [_edge(opened)])
    _select(studio_user, opened, [second])

    assert (_edit(opened).selected_nodes, _edit(opened).selected_edges) == ({second}, set())
    assert len(heard) == 2, "the panels follow each selection"


async def test_the_active_node_is_the_one_the_browser_marks(studio_user, studio):
    """Not some node of the selection: the one the user clicked last."""
    opened = await _open(studio_user, studio)
    middle = opened.nodes[1]

    _select(studio_user, opened, opened.nodes, active=middle)

    assert _edit(opened).active_node.node_id == middle
    assert opened.session.context.active_component == _edit(opened).active_node.registry_key


async def test_an_active_edge_leaves_no_active_node(studio_user, studio):
    """One element is active at a time, of either kind."""
    opened = await _open(studio_user, studio)
    first = opened.nodes[0]
    _select(studio_user, opened, [first], active=first)
    edge = _edge(opened)

    browser_sends(
        studio_user,
        SelectionChangedEvent(selectedNodes=[first], selectedEdges=[edge], activeEdgeId=edge),
        opened,
    )

    assert _edit(opened).active_node is None
    assert _edit(opened).active_edge.edge_id == edge


async def test_a_selection_without_an_active_element_clears_the_active_one(studio_user, studio):
    """A box selection marks none: the node active before it is active no longer."""
    opened = await _open(studio_user, studio)
    first = opened.nodes[0]
    _select(studio_user, opened, [first], active=first)

    _select(studio_user, opened, opened.nodes[:2])

    assert (_edit(opened).active_node, _edit(opened).active_edge) == (None, None)
    assert opened.session.context.active_component is None


# ---------------------------------------------------------------------------
# Copy
# ---------------------------------------------------------------------------


async def test_copy_puts_the_selection_and_its_edges_in_the_sessions_clipboard(studio_user, studio):
    opened = await _open(studio_user, studio)
    first, second, _third = opened.nodes
    _select(studio_user, opened, [first, second], [_edge(opened)])

    _send(studio_user, opened, Copy)

    payload = _edit(opened).clipboard.payload
    assert set(payload["nodes"]) == {first, second}
    assert set(payload["edges"]) == {_edge(opened)}


async def test_a_second_copy_replaces_the_first(studio_user, studio):
    opened = await _open(studio_user, studio)
    first, second, _third = opened.nodes
    _select(studio_user, opened, [first])
    _send(studio_user, opened, Copy)

    _select(studio_user, opened, [second])
    _send(studio_user, opened, Copy)

    assert set(_edit(opened).clipboard.payload["nodes"]) == {second}


async def test_copy_gives_the_browser_the_same_text_for_the_os_clipboard(studio_user, studio):
    """Another studio, or another browser tab, pastes from the OS clipboard."""
    opened = await _open(studio_user, studio)
    texts = _copied_texts(studio_user)
    _select(studio_user, opened, opened.nodes[:2])

    _send(studio_user, opened, Copy)

    (text,) = texts
    assert json.loads(text) == _edit(opened).clipboard.payload


# ---------------------------------------------------------------------------
# Paste
# ---------------------------------------------------------------------------


async def _two_copies(user: Any, opened: OpenGraph) -> tuple[str, dict[str, Any]]:
    """Copy two nodes, then one: the OS clipboard's text of the first, and the session's of the second."""
    texts = _copied_texts(user)
    _select(user, opened, opened.nodes[:2])
    _send(user, opened, Copy)
    _select(user, opened, [opened.nodes[2]])
    _send(user, opened, Copy)
    return texts[0], _edit(opened).clipboard.payload


@pytest.mark.parametrize(("os_is", "pasted"), [("older", 1), ("newer", 2)])
async def test_paste_takes_the_newer_of_the_os_clipboard_and_the_sessions(
    studio_user, studio, os_is, pasted
):
    """The OS clipboard may hold a copy made in another studio since; the newer copy is the one meant."""
    opened = await _open(studio_user, studio)
    older_text, session_payload = await _two_copies(studio_user, opened)
    os_payload = json.loads(older_text)
    if os_is == "newer":
        os_payload["source"]["timestamp"] = session_payload["source"]["timestamp"] + 1.0
    before = _nodes(opened)

    _send(studio_user, opened, _paste(opened, json.dumps(os_payload)))

    assert len(_nodes(opened) - before) == pasted


async def test_a_copy_from_an_older_studio_pastes(studio_user, studio):
    """Studios before #552 also wrote ``source.session_id``; their copies on the OS clipboard still paste."""
    opened = await _open(studio_user, studio)
    older_text, session_payload = await _two_copies(studio_user, opened)
    os_payload = json.loads(older_text)
    os_payload["source"] = {
        "session_id": "another-studio",
        "timestamp": session_payload["source"]["timestamp"] + 1.0,
    }
    before = _nodes(opened)

    _send(studio_user, opened, _paste(opened, json.dumps(os_payload)))

    assert len(_nodes(opened) - before) == 2, "the OS clipboard's two nodes, not the session's one"


async def test_text_that_is_not_a_haywire_copy_leaves_the_paste_to_the_sessions_clipboard(
    studio_user, studio
):
    """The OS clipboard holds whatever the user copied last anywhere, JSON from another program too."""
    opened = await _open(studio_user, studio)
    _select(studio_user, opened, [opened.nodes[0]])
    _send(studio_user, opened, Copy)
    before = _nodes(opened)

    _send(studio_user, opened, _paste(opened, json.dumps({"nodes": {}, "edges": {}})))

    assert len(_nodes(opened) - before) == 1


@pytest.mark.parametrize(
    "text",
    ["", "hello", json.dumps({"haywire_clipboard": True, "nodes": {}, "edges": {}})],
    ids=["empty", "not haywire", "no source"],
)
async def test_with_nothing_to_paste_paste_adds_nothing_and_says_so(studio_user, studio, text):
    opened = await _open(studio_user, studio)
    before = _nodes(opened)
    notices = len(studio_user.notify.messages)

    _send(studio_user, opened, _paste(opened, text))

    assert _nodes(opened) == before
    assert len(studio_user.notify.messages) == notices + 1, "the user is told"


@pytest.mark.parametrize("count", [2, 1])
async def test_what_a_paste_adds_becomes_the_selection(studio_user, studio, count):
    """In the session and on the canvas; a sole pasted node is also the active one, several are not."""
    opened = await _open(studio_user, studio)
    _select(studio_user, opened, opened.nodes[:count], active=opened.nodes[0])
    _send(studio_user, opened, Copy)
    log = record_browser(studio_user)
    heard = _heard(opened)
    before = _nodes(opened)

    _send(studio_user, opened, _paste(opened))

    pasted = _nodes(opened) - before
    assert len(pasted) == count
    assert _edit(opened).selected_nodes == pasted
    (sole,) = pasted if count == 1 else (None,)
    active = _edit(opened).active_node
    assert (active.node_id if active is not None else None) == sole
    (shown,) = log.of_type(SyncSelectionsEvent.event_type)
    assert set(shown["nodes"]) == pasted
    assert shown["active"] == ({"kind": "node", "id": sole} if sole else {"kind": "", "id": ""})
    assert heard, "the panels follow the pasted selection"


# ---------------------------------------------------------------------------
# Select All
# ---------------------------------------------------------------------------


async def test_select_all_selects_every_node_with_none_active_and_tells_the_browser(studio_user, studio):
    opened = await _open(studio_user, studio)
    _select(studio_user, opened, [opened.nodes[0]], active=opened.nodes[0])
    log = record_browser(studio_user)
    heard = _heard(opened)

    _send(studio_user, opened, SelectAll)

    assert _edit(opened).selected_nodes == set(opened.nodes)
    assert (_edit(opened).active_node, opened.session.context.active_component) == (None, None)
    (shown,) = log.of_type(SyncSelectionsEvent.event_type)
    assert set(shown["nodes"]) == set(opened.nodes)
    assert heard, "the panels follow"


async def test_select_all_again_clears_the_selection(studio_user, studio):
    opened = await _open(studio_user, studio)

    _send(studio_user, opened, SelectAll, SelectAll)

    assert _edit(opened).selected_nodes == set()


async def test_select_all_leaves_out_a_locked_node(studio_user, studio):
    opened = await _open(studio_user, studio)
    locked = opened.nodes[2]
    opened.entry.graph.get_node_wrapper(locked).node.props.locked = True

    _send(studio_user, opened, SelectAll)

    assert _edit(opened).selected_nodes == set(opened.nodes) - {locked}


async def test_select_all_on_the_stage_leaves_out_a_node_off_it(studio_user, studio):
    """Cut and Delete act on this selection: an off-stage node in it would be lost unseen (#469)."""
    opened = await open_graph_editor(studio_user, studio, nodes=[_ADD, _ADD], prepare=_on_stage(0))
    _show(studio_user, "stage")

    _send(studio_user, opened, SelectAll)

    assert _edit(opened).selected_nodes == {opened.nodes[0]}


# ---------------------------------------------------------------------------
# Cut and Duplicate
# ---------------------------------------------------------------------------


async def test_cut_keeps_the_nodes_in_the_clipboard_and_one_undo_brings_them_back(studio_user, studio):
    opened = await _open(studio_user, studio)
    cut = opened.nodes[2]
    _select(studio_user, opened, [cut])

    _send(studio_user, opened, Cut)

    assert cut not in _nodes(opened)
    assert set(_edit(opened).clipboard.payload["nodes"]) == {cut}
    assert opened.entry.editor.undo()
    assert cut in _nodes(opened)


async def test_duplicate_puts_the_copy_beside_the_original_and_selects_it(studio_user, studio):
    opened = await _open(studio_user, studio)
    original = opened.nodes[2]
    _select(studio_user, opened, [original], active=original)
    before = _nodes(opened)

    _send(studio_user, opened, Duplicate)

    (copy,) = _nodes(opened) - before
    graph = opened.entry.graph
    x, y = graph.get_node_wrapper(original).node.props.get_position(PATCH)
    assert graph.get_node_wrapper(copy).node.props.get_position(PATCH) == (
        x + DUPLICATE_OFFSET,
        y + DUPLICATE_OFFSET,
    )
    assert _edit(opened).selected_nodes == {copy}
    assert _edit(opened).active_node.node_id == copy


async def test_duplicate_leaves_both_clipboards_alone(studio_user, studio):
    opened = await _open(studio_user, studio)
    _select(studio_user, opened, [opened.nodes[0]])
    _send(studio_user, opened, Copy)
    clipboard = _edit(opened).clipboard
    texts = _copied_texts(studio_user)
    _select(studio_user, opened, [opened.nodes[2]])

    _send(studio_user, opened, Duplicate)

    assert _edit(opened).clipboard is clipboard
    assert texts == []


async def test_duplicate_of_edges_alone_adds_nothing(studio_user, studio):
    opened = await _open(studio_user, studio)
    _select(studio_user, opened, [], [_edge(opened)])
    before = _nodes(opened), set(opened.entry.graph.edge_wrappers)

    _send(studio_user, opened, Duplicate)

    assert (_nodes(opened), set(opened.entry.graph.edge_wrappers)) == before


# ---------------------------------------------------------------------------
# the keyboard verbs act on the graph they are addressed to
# ---------------------------------------------------------------------------


async def _side_by_side(user: Any, studio: Any) -> tuple[OpenGraph, OpenGraph]:
    """Two editors side by side; the left one's nodes and their edge selected, the right one addressed."""
    left, right = await open_side_by_side(user, studio, [[_ADD, _ADD]], [[_ADD]])
    selected, addressed = left.graphs[0], right.graphs[0]
    assert selected.entry.editor.create_edge(*selected.nodes[:1], "result", selected.nodes[1], "value_a")
    selected.entry.graph.force_validation()
    _select(user, selected, selected.nodes, [_edge(selected)])
    return selected, addressed


async def test_copy_addressed_to_another_graph_leaves_the_clipboards_alone(studio_user, studio):
    selected, addressed = await _side_by_side(studio_user, studio)
    texts = _copied_texts(studio_user)

    _send(studio_user, addressed, Copy, Cut)

    assert _edit(selected).clipboard is None
    assert texts == []


async def test_delete_or_duplicate_addressed_to_another_graph_changes_neither(studio_user, studio):
    selected, addressed = await _side_by_side(studio_user, studio)
    graphs = _nodes(selected), _nodes(addressed)

    _send(studio_user, addressed, Delete, Duplicate)

    assert (_nodes(selected), _nodes(addressed)) == graphs
    assert studio_user.notify.messages == []


async def test_a_verb_takes_only_the_addressed_graphs_part_of_the_selection(studio_user, studio):
    """A selection may hold ids of another graph; Copy and Delete take this graph's, not fail on them."""
    selected, addressed = await _side_by_side(studio_user, studio)
    (own,) = addressed.nodes
    edit = _edit(addressed)
    edit.selected_nodes = edit.selected_nodes | {own}  # both panes' nodes, as a session can hold

    _send(studio_user, addressed, Copy, Delete)

    assert set(edit.clipboard.payload["nodes"]) == {own}
    assert _nodes(addressed) == set()
    assert len(_nodes(selected)) == 2
    assert len(selected.entry.graph.edge_wrappers) == 1


async def test_delete_of_this_graphs_edges_alone_removes_them(studio_user, studio):
    opened = await _open(studio_user, studio)
    edit = _edit(opened)
    edit.selected_nodes = {"a node of another graph"}
    edit.selected_edges = {_edge(opened)}

    _send(studio_user, opened, Delete)

    assert set(opened.entry.graph.edge_wrappers) == set()
    assert len(_nodes(opened)) == 3


async def test_a_node_taken_off_the_stage_leaves_the_stage_selection_and_is_no_longer_active(
    studio_user, studio
):
    """The stage no longer shows it: the session must not keep acting on it, nor its panels show it."""
    opened = await open_graph_editor(studio_user, studio, nodes=[_ADD, _ADD], prepare=_on_stage(0, 1))
    opened.entry.graph.force_validation()
    _show(studio_user, "stage")
    first, second = opened.nodes
    _select(studio_user, opened, [first, second], active=first)
    heard = _heard(opened)

    assert opened.entry.editor.remove_from_stage([first])
    opened.entry.graph.force_validation()

    assert _edit(opened).selected_nodes == {second}
    assert (_edit(opened).active_node, opened.session.context.active_component) == (None, None)
    assert heard, "the panels follow"
