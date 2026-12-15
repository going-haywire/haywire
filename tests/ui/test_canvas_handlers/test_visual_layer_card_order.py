"""A canvas keeps its cards in graph order in the DOM, so equal-z cards paint as ``stacking_order`` says.

Cards sharing a z-index paint in DOM order; the model breaks the tie by graph order. A card
mounted later (a node put on stage) must therefore land at its graph position, not at the end.
A real graph editor (``tests/graph_editor/real_editor.py``) shows its stage, and the test reads
the order of the cards the stage canvas holds.
"""

from __future__ import annotations

import pytest

from tests.graph_editor.real_editor import canvas_of, open_graph_editor
from tests.graph_editor.test_graph_editor_views import _on_stage, _view_on_screen
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_PRINT = "haybale-testing:node:PrintProbeNode"


def _cards_in_dom_order(user) -> list[str]:
    """The node ids of the cards the canvas on screen holds, in DOM order.

    Read from the canvas's own children: a card's inner elements carry its node id too.
    """
    return [
        el.props["data-node-id"]
        for el in canvas_of(user).default_slot.children
        if "data-node-id" in el.props
    ]


async def test_a_card_put_on_stage_later_lands_at_its_graph_position(studio_user, studio):
    opened = await open_graph_editor(
        studio_user, studio, nodes=[_PRINT, _PRINT, _PRINT], prepare=_on_stage(0, 2, open_view="stage")
    )
    first, middle, last = opened.nodes
    assert _view_on_screen(studio_user) == "stage"
    assert await eventually(lambda: _cards_in_dom_order(studio_user) == [first, last])

    opened.entry.graph.get_node_wrapper(middle).node.props.on_stage = True
    opened.entry.graph.force_validation()  # the studio's tick, which the canvas follows

    assert await eventually(lambda: middle in _cards_in_dom_order(studio_user)), "the card was mounted"
    assert _cards_in_dom_order(studio_user) == [first, middle, last]
