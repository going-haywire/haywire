"""A fold opened on a stage card opens the node's one fold, and the patch card follows.

A node has one open state per fold, which both of its cards draw. A real graph editor
(``tests/graph_editor/real_editor.py``) holds a Fold Probe on the stage, its ``advanced`` fold closed;
a test clicks the fold's header on the stage card and reads the node and both cards on the page.
"""

from __future__ import annotations

from typing import Any

import pytest
from nicegui.testing.user_interaction import UserInteraction

from haywire.ui.components.number.drag import NumberDrag
from tests.graph_editor.real_editor import OpenGraph, canvases_of, open_graph_editor
from tests.graph_editor.test_graph_editor_views import _on_stage, _show, _view, _view_on_screen
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_FOLDS = "haybale-testing:node:FoldProbeNode"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _cards(user: Any, opened: OpenGraph) -> dict[str, Any]:
    """The element holding the node's card on each canvas that has drawn one, by view."""
    node = opened.nodes[0]
    found = {}
    for canvas in canvases_of(user, opened):
        card = next((el for el in canvas.descendants() if el.props.get("data-node-id") == node), None)
        if card is not None:
            found[_view(canvas)] = card
    return found


def _fields(card: Any) -> int:
    return len([el for el in card.descendants() if isinstance(el, NumberDrag)])


def _header(card: Any, fold: str) -> Any:
    return next((el for el in card.descendants() if el.props.get("data-hw-fold-id") == fold), None)


async def test_opening_a_fold_on_a_stage_card_opens_it_on_the_node_and_the_patch_card(studio_user, studio):
    opened = await open_graph_editor(
        studio_user, studio, nodes=[_FOLDS], prepare=_on_stage(0, open_view="patch")
    )
    opened.entry.graph.force_validation()  # the studio's tick has run since the graph was made
    _show(studio_user, "stage")
    assert await eventually(lambda: _view_on_screen(studio_user) == "stage")
    assert await eventually(lambda: set(_cards(studio_user, opened)) == {"patch", "stage"})
    node = opened.entry.graph.get_node_wrapper(opened.nodes[0]).node
    assert node.value("advanced") is False
    closed = {view: _fields(card) for view, card in _cards(studio_user, opened).items()}
    header = _header(_cards(studio_user, opened)["stage"], "advanced")
    assert header is not None, "the stage card draws the fold"

    UserInteraction(studio_user, {header}, None).click()
    opened.entry.graph.force_validation()

    assert node.value("advanced") is True
    assert await eventually(lambda: _fields(_cards(studio_user, opened)["patch"]) == closed["patch"] + 1)
    assert _fields(_cards(studio_user, opened)["stage"]) == closed["stage"] + 1
