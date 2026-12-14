"""The graph editor treats a stand-in node like any other: its card, its redraw and its toolbar.

A stand-in holds a node that could not be built, so its wrapper carries a node of another class
(``tests/core/test_node/test_stand_in.py``). Each test runs for both causes: a node whose library is
missing, and a node whose constructor raises. A real graph editor
(``tests/graph_editor/real_editor.py``) opens the graph as if from its file, the stand-in in it; a
test reads the card on the canvas and the toolbar the browser's selection opens.
"""

from __future__ import annotations

from typing import Any

import pytest

from haywire.api.workbench import hui
from tests.graph_editor.real_editor import OpenGraph, canvas_of, open_graph_editor
from tests.graph_editor.test_selection_toolbar_provider import _buttons, _toolbar
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_UNKNOWN = "haybale-testing:node:NoSuchNode"
_PRINT = "haybale-testing:node:PrintProbeNode"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture(params=["unknown_key", "constructor_raises"])
async def stand_in(request, studio_user, studio, construction_fails) -> OpenGraph:
    """An editor on a graph holding one stand-in, its card on the canvas."""

    def prepare(entry: Any) -> None:
        if request.param == "constructor_raises":
            construction_fails(1)
        key = _UNKNOWN if request.param == "unknown_key" else _PRINT
        wrapper = entry.graph.create_node_wrapper(key, position=(10.0, 20.0))
        assert wrapper is not None
        assert wrapper.is_stand_in
        if request.param == "constructor_raises":
            assert wrapper.state.error_instantiate is not None

    opened = await open_graph_editor(studio_user, studio, prepare=prepare)
    opened.entry.graph.force_validation()  # the studio's tick has run since the graph was made
    opened.nodes.extend(opened.entry.graph.node_wrappers)
    assert await eventually(lambda: _card(studio_user, opened) is not None), "the canvas has drawn the card"
    return opened


def _card(user: Any, opened: OpenGraph) -> Any:
    node = opened.nodes[0]
    return next((el for el in canvas_of(user).descendants() if el.props.get("data-node-id") == node), None)


async def test_a_stand_in_card_is_drawn_anew_on_a_redraw(studio_user, stand_in):
    drawn = {el.id for el in _card(studio_user, stand_in).descendants()}
    assert drawn, "the card holds its face"

    stand_in.entry.graph.request_node_redraw(stand_in.nodes[0])
    stand_in.entry.graph.force_validation()

    redrawn = {el.id for el in _card(studio_user, stand_in).descendants()}
    assert drawn - redrawn, "the old face is gone"
    assert redrawn - drawn, "a new face is drawn in its place"


async def test_a_stand_in_is_offered_the_toolbar_of_any_node(studio_user, stand_in):
    """Not taken for a reroute (which is offered no Fold and no appearance)."""
    toolbar = await _toolbar(studio_user, stand_in.nodes[0])

    assert {hui.icon.node_collapse, hui.icon.theme} <= _buttons(toolbar)
