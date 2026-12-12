"""A card follows its node across a rebuild: what the node's props say after it, the card shows.

A rebuild replaces the node, and its props drop the card's subscriptions with it; the card must
subscribe to the new node, or a resize, a lock or a detail rank set after a Reset never reaches it.

A real graph editor (``tests/graph_editor/real_editor.py``) draws the card, and the node is rebuilt
from the selection menu's Rebuild ▸ Reset, which the browser right-clicks
(``test_ui_node_stacking._reset``). A test then writes the new node's props and reads the card's
element on the page. A hot reload goes through the same refresh of the card, which reads no reason;
how the reloaded node keeps its data is core's (``tests/core/test_node/test_reload_previous_setup.py``).
"""

from __future__ import annotations

from typing import Any

import pytest

from haywire.core.types import NodeDetail
from tests.graph_editor.real_editor import OpenGraph
from tests.graph_editor.test_ui_node_stacking import _card, _opened, _reset
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


async def _rebuilt(user: Any, studio: Any) -> tuple[OpenGraph, Any]:
    """An editor on one node, rebuilt from the menu; the second item is the new node's props."""
    opened = await _opened(user, studio, "patch")
    wrapper = opened.entry.graph.get_node_wrapper(opened.nodes[0])
    old = wrapper.node

    await _reset(user, opened)
    assert await eventually(lambda: opened.entry.graph.force_validation() or wrapper.node is not old)
    return opened, wrapper.node.props


def _slot(user: Any, opened: OpenGraph) -> Any:
    """The element the card's skin is drawn in, which carries its size."""
    (slot,) = [el for el in _card(user, opened).descendants() if "ui-node-slot" in el.classes]
    return slot


async def test_a_size_set_after_a_reset_sizes_the_card(studio_user, studio):
    opened, props = await _rebuilt(studio_user, studio)

    props.width = 333
    props.size_adapt = "manual"

    assert _slot(studio_user, opened).style.get("min-width") == "333px"


async def test_a_lock_set_after_a_reset_marks_the_card(studio_user, studio):
    """The canvas reads the mark to keep a locked card from being dragged."""
    opened, props = await _rebuilt(studio_user, studio)

    props.locked = True
    assert _card(studio_user, opened).props.get("data-node-props-locked") == "true"
    props.locked = False
    assert "data-node-props-locked" not in _card(studio_user, opened).props


async def test_a_detail_rank_set_after_a_reset_marks_the_card(studio_user, studio):
    """The canvas hides a card's rows by the mark."""
    opened, props = await _rebuilt(studio_user, studio)
    rank = next(r for r in NodeDetail if r != props.detail)

    props.detail = rank

    assert _card(studio_user, opened).props.get("data-node-props-detail") == rank.value


async def test_a_reset_after_a_manual_resize_lets_the_card_size_itself_again(studio_user, studio):
    opened, props = await _rebuilt(studio_user, studio)
    props.width = 333
    props.size_adapt = "manual"
    assert _slot(studio_user, opened).style.get("min-width") == "333px"

    await _reset(studio_user, opened)

    assert await eventually(
        lambda: opened.entry.graph.force_validation() or "min-width" not in _slot(studio_user, opened).style
    )
