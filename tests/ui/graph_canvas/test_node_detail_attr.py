"""A card is marked with the detail rank its node is drawn at, for the canvas to hide rows by.

The mark is always there: every node resolves to some rank, and a rank the card cannot read,
such as one saved before the ranks changed, draws the card in full.

A real graph editor (``tests/graph_editor/real_editor.py``) draws the card; a test writes the
node's Detail setting, or opens a graph that holds one, and reads the card on the page.
"""

from __future__ import annotations

from typing import Any

import pytest

from haywire.core.types import NodeDetail
from tests.graph_editor.real_editor import OpenGraph, open_graph_editor
from tests.ui.graph_canvas.test_node_size_apply import _card
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_ADD = "haybale-testing:node:AddFloatProbeNode"


async def _opened(user: Any, studio: Any, prepare: Any = None) -> OpenGraph:
    """An editor on one node, its card on the canvas."""
    opened = await open_graph_editor(user, studio, nodes=[_ADD], prepare=prepare)
    assert await eventually(lambda: _card(user, opened) is not None), "the canvas has mounted the card"
    return opened


def _mark(user: Any, opened: OpenGraph) -> str | None:
    return _card(user, opened).props.get("data-node-props-detail")


def _props(opened: OpenGraph) -> Any:
    return opened.entry.graph.get_node_wrapper(opened.nodes[0]).node.props


async def test_a_card_is_marked_with_its_rank_and_follows_a_change(studio_user, studio):
    opened = await _opened(studio_user, studio)
    assert _mark(studio_user, opened) == NodeDetail.FULL.value, "a new node is drawn in full"

    _props(opened).detail = NodeDetail.PINS.value

    assert _mark(studio_user, opened) == NodeDetail.PINS.value


async def test_a_saved_rank_the_card_cannot_read_draws_it_in_full(studio_user, studio):
    """``compact`` was a rank once; the canvas has no rule for it, so it must not reach the page."""

    def saved_with_an_old_rank(entry: Any) -> None:
        (wrapper,) = entry.graph.node_wrappers.values()
        wrapper.node.props.detail = "compact"

    opened = await _opened(studio_user, studio, prepare=saved_with_an_old_rank)

    assert _props(opened).detail == "compact"
    assert _mark(studio_user, opened) == NodeDetail.FULL.value
