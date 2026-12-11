"""The selection toolbar redraws when an edit names something selected, and only then.

A real graph editor (``tests/graph_editor/real_editor.py``) opens on Add nodes; the selection and
where it sits come from the browser, and the toolbar is the popup that opens above it. Every
edit of a node or an edge, by any session, an agent, an undo or a redo, reaches the graph's
validation, which this test runs as the studio's tick does. A redraw clears the toolbar and draws
it anew, so a test reads whether the buttons it saw are still on the page, or which ones show.
``test_selection_toolbar_provider.py`` has the edit of the selected node made from elsewhere.
"""

from __future__ import annotations

from typing import Any

import pytest
from nicegui import ui

from haywire.api.workbench import hui
from haywire.core.types.enums import Propagation
from haywire.ui.components.graph.event_definitions import SelectionChangedEvent
from haywire.ui.components.popup.popup import Popup
from tests.graph_editor.real_editor import OpenGraph, browser_sends, open_graph_editor
from tests.graph_editor.test_canvas_event_gating import _open_popups
from tests.graph_editor.test_selection_toolbar_provider import (
    _BOUNDS,
    _buttons,
    _fold,
    _reasons,
    _ticked,
    _toolbar,
)
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_ADD = "haybale-testing:node:AddFloatProbeNode"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _wired(entry: Any) -> None:
    """Wire ``a.result → b.value_a``; a float edge, which can be lazy or eager."""
    a, b = entry.graph.node_wrappers
    assert entry.editor.create_edge(a, "result", b, "value_a")


async def _opened(user: Any, studio: Any) -> OpenGraph:
    """An editor over two Add nodes ``a → b``."""
    opened = await open_graph_editor(user, studio, nodes=[_ADD, _ADD], prepare=_wired)
    _ticked(opened)  # the studio's tick has run since the graph was made
    return opened


def _drawn(toolbar: Popup) -> set[int]:
    """The ids of the buttons the toolbar shows now."""
    return {el.id for el in toolbar.descendants() if isinstance(el, ui.button)}


def _redrawn(user: Any, before: set[int]) -> bool:
    """Whether the toolbar was drawn anew since it showed the buttons ``before``."""
    return before.isdisjoint(user.client.elements)


async def test_an_undo_and_a_redo_of_the_selection_each_redraw_the_toolbar(studio_user, studio):
    opened = await _opened(studio_user, studio)
    node = opened.nodes[0]
    toolbar = await _toolbar(studio_user, node)
    _fold(opened, node)
    assert await eventually(lambda: _ticked(opened) and hui.icon.node_expand in _buttons(toolbar))

    opened.entry.editor.undo()
    assert await eventually(lambda: _ticked(opened) and hui.icon.node_collapse in _buttons(toolbar))

    opened.entry.editor.redo()
    assert await eventually(lambda: _ticked(opened) and hui.icon.node_expand in _buttons(toolbar))


async def test_an_edit_of_a_selected_edge_redraws_the_toolbar(studio_user, studio):
    opened = await _opened(studio_user, studio)
    (edge,) = opened.entry.graph.edge_wrappers
    browser_sends(
        studio_user, SelectionChangedEvent(selectedNodes=[], selectedEdges=[edge], activeNodeId="")
    )
    browser_sends(studio_user, _BOUNDS)
    assert await eventually(lambda: len(_open_popups(studio_user)) == 1)
    (toolbar,) = _open_popups(studio_user)
    before = _drawn(toolbar)
    assert before

    assert opened.entry.editor.set_edge_propagation(edge, Propagation.EAGER)

    assert await eventually(lambda: _ticked(opened) and _redrawn(studio_user, before))


async def test_an_edit_of_a_node_not_selected_leaves_the_toolbar_as_drawn(studio_user, studio):
    opened = await _opened(studio_user, studio)
    selected, other = opened.nodes
    toolbar = await _toolbar(studio_user, selected)
    before = _drawn(toolbar)
    reported = _reasons(opened)

    _fold(opened, other)

    assert await eventually(lambda: _ticked(opened) and other in reported), "the edit reached the canvas"
    assert not _redrawn(studio_user, before)
    assert _open_popups(studio_user) == [toolbar]
