"""A resize on the canvas writes the node's size, as one undo step that also holds a move.

The browser sends a resize once, at its end, with the new size and size mode; a drag on a top or
left edge also sends where the card's corner went. A real graph editor
(``tests/graph_editor/real_editor.py``) receives it as the browser sends it, and the test reads
the node's props, what one undo puts back, and the header's Undo.
"""

from __future__ import annotations

from typing import Any

import pytest

from haywire.core.node.layout import PATCH, STAGE, LayoutChannel
from haywire.ui.components.graph.event_definitions import UserResizeEndEvent
from tests.graph_editor.real_editor import OpenGraph, browser_sends, open_graph_editor
from tests.graph_editor.test_graph_editor_views import _on_stage, _view_on_screen
from tests.ui.test_canvas_handlers.test_interaction_handlers import at, create, undo_until
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_PRINT = "haybale-testing:node:PrintProbeNode"
_IMAGE_INFO = "haybale-image:node:ImageInfoNode"  # outlets named width and height


def _size(opened: OpenGraph, node: str, channel: LayoutChannel = PATCH) -> tuple[Any, Any, Any]:
    """``node``'s size and size mode in ``channel``: ``(width, height, size_adapt)``."""
    props = opened.entry.graph.get_node_wrapper(node).node.props
    return (
        getattr(props, channel.width),
        getattr(props, channel.height),
        getattr(props, channel.size_adapt),
    )


def _resize(user: Any, node: str, width: float, height: float, size_adapt: str, **corner: float) -> None:
    browser_sends(
        user, UserResizeEndEvent(nodeId=node, width=width, height=height, size_adapt=size_adapt, **corner)
    )


async def test_a_resize_writes_the_nodes_size_and_size_mode(studio_user, studio):
    opened = await open_graph_editor(studio_user, studio, nodes=[_PRINT])
    (node,) = opened.nodes

    _resize(studio_user, node, 300.0, 180.0, "manual_width")

    assert _size(opened, node) == (300.0, 180.0, "manual_width")


async def test_a_resize_sticks_on_a_node_with_ports_named_width_and_height(studio_user, studio):
    """The size is the card's, not the ports': an Image Info node's outlets must not take the write."""
    opened = await open_graph_editor(studio_user, studio, nodes=[_IMAGE_INFO])
    (node,) = opened.nodes

    _resize(studio_user, node, 300.0, 180.0, "manual")

    assert _size(opened, node) == (300.0, 180.0, "manual")


async def test_a_resize_from_the_top_left_moves_the_node_in_the_same_undo_step(studio_user, studio):
    opened = await open_graph_editor(studio_user, studio, nodes=[_PRINT])
    (node,) = opened.nodes
    before_size, before_at = _size(opened, node), at(opened, node)

    _resize(studio_user, node, 260.0, 160.0, "manual", posX=40.0, posY=20.0)
    assert (_size(opened, node), at(opened, node)) == ((260.0, 160.0, "manual"), (40.0, 20.0))
    opened.entry.editor.undo()

    assert (_size(opened, node), at(opened, node)) == (before_size, before_at)


async def test_a_resize_between_two_edits_is_undone_on_its_own(studio_user, studio):
    """The edits fall in one grouping window with the resize: only its fences keep them apart."""
    opened = await open_graph_editor(studio_user, studio, nodes=[_PRINT])
    (node,) = opened.nodes
    before = _size(opened, node)
    first = create(studio_user, opened)
    _resize(studio_user, node, 300.0, 180.0, "manual")
    second = create(studio_user, opened)

    undo_until(opened, second)
    assert _size(opened, node) == (300.0, 180.0, "manual"), (
        "the resize stays when the edit after it is undone"
    )
    opened.entry.editor.undo()

    assert _size(opened, node) == before
    assert opened.entry.graph.get_node_wrapper(first) is not None, "the edit before the resize stays"


async def test_a_resize_on_the_stage_writes_the_stage_size(studio_user, studio):
    opened = await open_graph_editor(
        studio_user, studio, nodes=[_PRINT], prepare=_on_stage(0, open_view="stage")
    )
    (node,) = opened.nodes
    assert _view_on_screen(studio_user) == "stage"
    in_the_patch = _size(opened, node)

    _resize(studio_user, node, 300.0, 180.0, "manual", posX=STAGE.origin + 40.0, posY=STAGE.origin + 20.0)

    assert _size(opened, node, STAGE) == (300.0, 180.0, "manual")
    assert opened.entry.graph.get_node_wrapper(node).node.props.get_position(STAGE) == (40.0, 20.0)
    assert _size(opened, node) == in_the_patch


async def test_a_resize_enables_the_headers_undo_at_once(studio_user, studio):
    """A size write marks a value edit, which announces nothing once the document is unsaved, so the
    resize tells the header itself (regression: Undo stayed greyed until the next validating edit).

    Undo is read before the event loop turns: the validation the size write queues would refresh
    the header too, a debounce later.
    """
    opened = await open_graph_editor(studio_user, studio, nodes=[_PRINT])
    (node,) = opened.nodes
    opened.entry.graph.force_validation()  # the node's first validation, as the studio's tick runs it
    assert await eventually(lambda: opened.entry.unsaved)
    opened.entry.editor.history_manager.clear()
    (undo,) = [el for el in opened.panel.descendants() if el.props.get("icon") == "undo"]
    assert await eventually(lambda: not undo.enabled), "nothing to undo yet"

    _resize(studio_user, node, 300.0, 180.0, "manual")

    assert undo.enabled
