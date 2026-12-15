"""A drag on the canvas moves the dragged nodes where they were dropped, as one undo step.

The browser sends a drag as three events: its start, one update carrying the final snapped
positions, and its end. The start and the end fence the move, so the drag is a step of its own in
the history and never merges with an edit made just before it. A real graph editor
(``tests/graph_editor/real_editor.py``) receives the events as the browser sends them, and the
test reads where the nodes are and what one undo puts back. The same on the stage is
``tests/graph_editor/test_stage_parity.py``'s
(``test_a_drag_on_the_stage_moves_the_card_on_the_stage_only``).
"""

from __future__ import annotations

from typing import Any

import pytest

from haywire.core.node.layout import PATCH
from haywire.ui.components.graph.event_definitions import (
    NodeCreateRequestEvent,
    UserDragEndEvent,
    UserDragStartEvent,
    UserDragUpdateEvent,
)
from tests.graph_editor.real_editor import OpenGraph, browser_sends, open_graph_editor

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_PRINT = "haybale-testing:node:PrintProbeNode"


def drag(user: Any, to: dict[str, tuple[float, float]]) -> None:
    """Drag the nodes of ``to`` to its canvas positions, as the browser sends a drag."""
    nodes = list(to)
    browser_sends(user, UserDragStartEvent(nodes=nodes))
    browser_sends(user, UserDragUpdateEvent(positions={n: {"x": x, "y": y} for n, (x, y) in to.items()}))
    browser_sends(user, UserDragEndEvent(nodes=nodes))


def at(opened: OpenGraph, node: str) -> tuple[float, float]:
    """Where ``node`` sits in the patch, as the canvas draws it."""
    return PATCH.to_canvas(*opened.entry.graph.get_node_wrapper(node).node.props.get_position(PATCH))


async def test_a_drag_moves_the_dragged_nodes_where_they_were_dropped(studio_user, studio):
    opened = await open_graph_editor(studio_user, studio, nodes=[_PRINT, _PRINT])
    a, b = opened.nodes

    drag(studio_user, {a: (400.0, 300.0), b: (600.0, 320.0)})

    assert (at(opened, a), at(opened, b)) == ((400.0, 300.0), (600.0, 320.0))


def create(user: Any, opened: OpenGraph) -> str:
    """Make a node from the canvas menu, as the browser asks; return its id."""
    before = set(opened.entry.graph.node_wrappers)
    browser_sends(user, NodeCreateRequestEvent(registryKey=_PRINT, position={"x": 900.0, "y": 900.0}))
    (made,) = set(opened.entry.graph.node_wrappers) - before
    return made


def undo_until(opened: OpenGraph, gone: str) -> None:
    """Undo one step; it must take ``gone`` away."""
    opened.entry.editor.undo()
    assert opened.entry.graph.get_node_wrapper(gone) is None


async def test_a_drag_between_two_edits_is_undone_on_its_own(studio_user, studio):
    """The edits fall in one grouping window with the drag: only its fences keep them apart."""
    opened = await open_graph_editor(studio_user, studio, nodes=[_PRINT])
    (node,) = opened.nodes
    first = create(studio_user, opened)
    drag(studio_user, {node: (400.0, 300.0)})
    second = create(studio_user, opened)

    undo_until(opened, second)
    assert at(opened, node) == (400.0, 300.0), "the drag stays when the edit after it is undone"
    opened.entry.editor.undo()

    assert at(opened, node) != (400.0, 300.0)
    assert opened.entry.graph.get_node_wrapper(first) is not None, "the edit before the drag stays"
