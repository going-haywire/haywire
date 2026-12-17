"""A Group's card and a macro placement's card are marked enterable, for a double-click to enter.

A real graph editor (``tests/graph_editor/real_editor.py``) opens a graph holding the card, as
from its file; a test reads the card on the page. The double-click itself is the browser's
(``tests/ui/harness/test_enter_by_double_click.py``).
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.graph_editor.real_editor import OpenGraph, canvas_of, open_graph_editor
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_PRINT = "haybale-testing:node:PrintProbeNode"
_BLUR = "testlib:macro:Blur"  # a macro of the ``macros`` fixture
_CARD = "haywire-core:node:GraphNode"
_INPUT = "haywire-core:node:SubgraphInputNode"
_OUTPUT = "haywire-core:node:SubgraphOutputNode"


def _grouped(entry: Any) -> None:
    """A ``prepare`` folding the graph's one node into a Group, as a saved graph holds it."""
    (node,) = entry.graph.node_wrappers
    card, refusal = entry.editor.collapse_to_group([node], _CARD, _INPUT, _OUTPUT, label="Group")
    assert card is not None, refusal


async def _enterable(user: Any, studio: Any, node: str, prepare: Any = None) -> bool:
    """Whether the card of the graph's one node is marked enterable."""
    opened: OpenGraph = await open_graph_editor(user, studio, nodes=[node], prepare=prepare)
    (card_id,) = opened.entry.graph.node_wrappers

    def card() -> Any:
        return next(
            (el for el in canvas_of(user).descendants() if el.props.get("data-node-id") == card_id), None
        )

    assert await eventually(lambda: card() is not None), "the canvas has mounted the card"
    return card().props.get("data-node-enterable") == "true"


async def test_a_groups_card_is_enterable(studio_user, studio):
    assert await _enterable(studio_user, studio, _PRINT, prepare=_grouped)


async def test_a_macro_placements_card_is_enterable(studio_user, studio, macros):
    assert await _enterable(studio_user, studio, _BLUR)


async def test_a_plain_nodes_card_is_not(studio_user, studio):
    assert not await _enterable(studio_user, studio, _PRINT)
