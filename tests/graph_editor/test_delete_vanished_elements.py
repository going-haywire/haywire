"""A delete whose selection names an element the graph no longer has deletes the rest (#497).

A selection can name a node or edge deleted under a menu that was already open. The
delete comes from the browser (``UserRemoveEvent``) to a real editor
(``tests/graph_editor/real_editor.py``); the element vanishes through the editor first, as
another window's delete removes it.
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


async def _opened(user: Any, studio: Any, count: int, *locked: int) -> OpenGraph:
    """``count`` nodes in a chain, those at ``locked`` locked, as a graph saved that way."""

    def prepare(entry: Any) -> None:
        wrappers = list(entry.graph.node_wrappers.values())
        for upstream, downstream in zip(wrappers, wrappers[1:], strict=False):
            assert entry.editor.create_edge(upstream.node_id, "result", downstream.node_id, "value_a")
        for i in locked:
            wrappers[i].node.props.locked = True

    opened = await open_graph_editor(user, studio, nodes=[_ADD] * count, prepare=prepare)
    opened.entry.editor.history_manager.clear()
    return opened


def _vanish(opened: OpenGraph, nodes: list[str], edges: list[str]) -> None:
    assert opened.entry.editor.remove_elements(nodes, edges)


def _nodes(opened: OpenGraph) -> set[str]:
    return set(opened.entry.graph.node_wrappers)


async def test_a_vanished_node_leaves_the_rest_of_the_selection_deleted(studio_user, studio):
    opened = await _opened(studio_user, studio, 3)
    a, b, c = opened.nodes
    _vanish(opened, [b], [])

    browser_sends(studio_user, UserRemoveEvent(nodes=[a, b], edges=[]))

    assert _nodes(opened) == {c}


async def test_a_vanished_edge_leaves_the_rest_of_the_selection_deleted(studio_user, studio):
    opened = await _opened(studio_user, studio, 3)
    a, _b, _c = opened.nodes
    first, second = opened.entry.graph.edge_wrappers
    _vanish(opened, [], [first])

    browser_sends(studio_user, UserRemoveEvent(nodes=[a], edges=[first, second]))

    assert a not in _nodes(opened)
    assert not opened.entry.graph.edge_wrappers


async def test_a_vanished_node_is_not_counted_as_locked(studio_user, studio):
    """The notification counts what was deleted and the locked nodes skipped; a vanished node is neither."""
    opened = await _opened(studio_user, studio, 4, 1)
    a, b, c, d = opened.nodes
    _vanish(opened, [c], [])

    browser_sends(studio_user, UserRemoveEvent(nodes=[a, b, c, d], edges=[]))

    assert _nodes(opened) == {b}
    (told,) = studio_user.notify.messages
    assert re.findall(r"\d+", told) == ["2", "1"], "two deleted, one locked node skipped"
