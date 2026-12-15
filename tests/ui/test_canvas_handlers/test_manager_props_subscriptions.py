"""A canvas follows its graph's canvas-level props, and a closed one stops following them.

The graph outlives every canvas drawn for it (a tab closed, ``GraphEditor.draw()`` rebuilding its
canvases, a Group's level closed), so a canvas that leaves its props subscriptions behind pushes
values to a deleted element on the next edit. A real graph editor
(``tests/graph_editor/real_editor.py``) is opened as a tab of a real slot, and the test reads the
props and the style of the canvas element: what the browser is sent.
"""

from __future__ import annotations

from typing import Any

import pytest

from haywire.core.di.config import get_settings_registry, get_theme_registry
from tests.graph_editor.real_editor import canvas_of, open_graph_editor, open_graph_tabs
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


def _edge_defaults(canvas: Any) -> tuple[Any, Any, Any]:
    """The computed-edge head, head size and width the canvas element carries."""
    return (
        canvas.props.get("edge-arrow"),
        canvas.props.get("edge-arrow-size"),
        canvas.props.get("edge-width"),
    )


def _another_node_theme() -> str:
    """A registered node theme other than the studio's own, so a graph choosing it diverges."""
    studio_theme, _ = get_settings_registry().resolve("ui.node.default.skin.studio_node_theme")
    return next(key for key in get_theme_registry().list_node_theme_keys() if key != studio_theme)


async def test_an_edit_of_the_graphs_edge_defaults_reaches_its_canvas(studio_user, studio):
    opened = await open_graph_editor(studio_user, studio)
    canvas = canvas_of(studio_user)

    opened.entry.graph.props.edge_arrow = "filled"
    opened.entry.graph.props.edge_arrow_size = "xl"
    opened.entry.graph.props.edge_width = 4.0

    assert _edge_defaults(canvas) == ("filled", "xl", 4.0)


async def test_an_edit_of_the_graphs_node_theme_reaches_its_canvas(studio_user, studio):
    opened = await open_graph_editor(studio_user, studio)
    canvas = canvas_of(studio_user)
    assert not canvas.style, "the graph follows the studio's node theme"

    opened.entry.graph.props.node_theme = _another_node_theme()

    assert canvas.style, "the canvas carries the graph's own theme"


async def test_a_closed_tabs_canvas_no_longer_follows_the_graph(studio_user, studio):
    tabs = await open_graph_tabs(studio_user, studio, [[]])
    (opened,) = tabs.graphs
    canvas = canvas_of(studio_user)
    before = _edge_defaults(canvas)
    tabs.close(studio_user, opened)
    assert await eventually(lambda: not tabs.is_open(studio_user, opened))

    graph = opened.entry.graph  # still in the haystack: closing a tab does not close the document
    graph.props.edge_arrow = "filled"
    graph.props.edge_arrow_size = "xl"
    graph.props.edge_width = 4.0
    graph.props.node_theme = _another_node_theme()

    assert _edge_defaults(canvas) == before
    assert not canvas.style
