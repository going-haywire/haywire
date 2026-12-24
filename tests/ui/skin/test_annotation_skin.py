"""The annotation's card: a pin on the side its port id names, leaving outward, and a text widget.

``AnnotationSkin``'s docstring is the contract: an annotation node's swinglets (``right_2``: the
side, then the index) are drawn on the side their id names, with the one layout whose inlet side
is that side, so the pin's CSS side and its direction vector come from one source. The node
says which side a port is on (``AnnotationNode.side_of``); the skin must agree with it, or a
grown pin lands on another edge than the one its arrow attaches to. The card's one control is
the note's text widget: the card itself opens no editor.

Each card is drawn as the canvas draws it (``on_card.py``). A pin's side is the CSS side
``render_pin`` offsets it on, its vector the ``data-pin-dir-*`` props the canvas reads.
"""

from __future__ import annotations

from typing import Any

import pytest
from nicegui import ui

from haywire.barn.builtin.nodes.annotation import AnnotationNode
from haywire.barn.builtin.widgets.annotation_text_widget import AnnotationTextWidget
from tests.conftest import make_node
from tests.ui.skin.on_card import is_inside
from tests.ui.widget.on_page import send

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

#: The outward direction vector of each card side: an edge leaves the card away from it.
_OUTWARD = {"top": (0, -1), "right": (1, 0), "bottom": (0, 1), "left": (-1, 0)}


def _side(pin: ui.element) -> str:
    """The card side ``render_pin`` offsets ``pin`` on."""
    (side,) = [side for side in _OUTWARD if side in pin.style]
    return side


def _vector(pin: ui.element) -> tuple[int, int]:
    return int(pin.props["data-pin-dir-x"]), int(pin.props["data-pin-dir-y"])


async def _card(cards: Any, graph: Any, grown: list[str] | None = None) -> Any:
    """An annotation's card; ``grown`` are pins it grew where arrows attached (``right_2``)."""
    wrapper = make_node(graph, AnnotationNode.class_identity.registry_key)
    if grown:
        wrapper.node.restore_pins(grown)
    return await cards.draw(wrapper)


@pytest.mark.parametrize("side", list(_OUTWARD))
async def test_each_sides_open_slot_sits_on_that_side_leaving_outward(cards, graph, side):
    card = await _card(cards, graph)
    (pin,) = card.with_prop("data-pin-id", f"{side}_0")

    assert _side(pin) == side
    assert _vector(pin) == _OUTWARD[side]


async def test_the_skin_draws_each_pin_on_the_side_the_node_names(cards, graph):
    """A grown pin's index is any number (``left_12``): the skin reads its id as the node does."""
    card = await _card(cards, graph, grown=["right_2", "left_12", "top_1", "bottom_3"])
    sided = {
        pin_id: side
        for pin in card.pins()
        if (side := AnnotationNode.side_of(pin_id := str(pin.props["data-pin-id"]))) is not None
    }

    assert {"right_2", "left_12", "top_1", "bottom_3"} <= sided.keys()
    for pin in card.pins():
        pin_id = str(pin.props["data-pin-id"])
        if pin_id in sided:
            assert _side(pin) == sided[pin_id], pin_id
            assert _vector(pin) == _OUTWARD[sided[pin_id]], pin_id


async def test_the_card_draws_the_note_as_its_text_widget(cards, graph):
    card = await _card(cards, graph)

    widgets = list(card.widgets().values())
    assert [type(w) for w in widgets] == [AnnotationTextWidget]
    (textarea,) = [el for el in card.elements() if isinstance(el, ui.textarea)]
    assert is_inside(widgets[0].ui_element, textarea)


async def test_a_double_click_on_the_card_opens_no_editor_of_its_own(cards, graph, user):
    """The text widget edits the note; an editor of the card's own would be a second one."""
    card = await _card(cards, graph)
    before = card.elements()

    send(user, card.frame(), "dblclick")

    assert card.elements() == before
