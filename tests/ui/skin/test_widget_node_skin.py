"""The widget-node skin draws a widget node on the stage as its control, with the node's label on its left.

The expected behaviour is ``WidgetNodeSkin``'s docstring and ``BaseWidgetNode``'s:

- a widget node's stage skin is this one (``BaseWidgetNode.props.stage_skin``);
- it draws the node's label, then the widget of each outlet the node itself declares, never that
  of a setting promoted to a port;
- it draws no pins on the stage, and in the patch a pin per port on the side its direction names;
- it ignores the node's Detail (``honours_detail``);
- the node's *style* settings set the label's font, size, weight, slant, colour and alignment,
  the card's background and border, and where the label sits: left of the control (half the
  row, up to *Max Label Width*), above it, or nowhere. A node without the bag draws the default
  face;
- a fed control is a display: last write wins (``BaseWidgetNode``), so a menu keeps and shows a
  text its options do not list (``MenuNode``), and lists it only while it is the menu's value.

Each card is drawn on a page as a canvas draws it, through the studio's ``SkinFactory`` and a
``UINode`` (``on_card.py``); a widget node on stage is drawn by a stage view.
"""

from __future__ import annotations

from typing import Any

import pytest
from nicegui import ui

from haybale_core.keys import WIDGET_NODE_SKIN
from haybale_core.nodes.widgets.menu import MenuNode
from haybale_core.nodes.widgets.slider import FloatSliderNode
from haywire.core.access import LevelMode
from haywire.core.node.promotion import promote_setting, set_promoted_show_widget
from haywire.core.types import NodeDetail
from haywire.core.types.enums import PortType, ShowWidgetStrategy
from haywire.ui.access_stamp import stamped_mode
from tests.conftest import make_node
from tests.ui.skin.on_card import Card
from tests.ui.widget.on_page import send

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_LABEL = "data-widget-node-label"
_FACE = "data-widget-node-face"


def _on_stage(graph: Any, cls: Any, **style: Any) -> Any:
    """A widget node put on stage, its style bag set to ``style``."""
    wrapper = make_node(graph, cls.class_identity.registry_key)
    wrapper.node.props.on_stage = True
    node: Any = wrapper.node
    for name, value in style.items():
        setattr(node.style, name, value)
    return wrapper


def _controls(card: Card) -> list[Any]:
    """The card's controls: the elements a user operates below level mode ``edit``."""
    return [el for el in card.elements() if stamped_mode(el) is LevelMode.OPERATE]


def _label(card: Card) -> Any:
    (label,) = card.with_prop(_LABEL)
    return label


def _face(card: Card) -> Any:
    (face,) = card.with_prop(_FACE)
    return face


def _menu(card: Card) -> ui.select:
    (select,) = [el for el in card.elements() if isinstance(el, ui.select)]
    return select


def _shown(select: ui.select) -> str | None:
    """The item the browser shows in ``select``: the label of its model value, ``None`` when empty."""
    model = select.props["model-value"]
    return None if model is None else model["label"]


def _promote_max(wrapper: Any) -> str:
    """Promote the slider's ``range.max`` to an inlet whose widget always shows; return its port id."""
    promote_setting(wrapper.node, "range", "max", direction=PortType.INLET)
    port_id = type(wrapper.node.range).__dict__["max"].storage_key
    set_promoted_show_widget(wrapper.node, port_id, ShowWidgetStrategy.ALWAYS)
    return port_id


# =============================================================================
# The face
# =============================================================================


async def test_a_widget_nodes_stage_card_is_its_label_then_its_control(cards, graph):
    wrapper = _on_stage(graph, FloatSliderNode)

    card = await cards.draw(wrapper, stage=True)

    assert [el.text for el in card.with_prop(_LABEL)] == [wrapper.node.display_label]
    (control,) = _controls(card)
    order = card.elements()
    assert order.index(_label(card)) < order.index(control)


async def test_the_card_draws_no_control_of_a_promoted_setting(cards, graph):
    wrapper = _on_stage(graph, FloatSliderNode)
    _promote_max(wrapper)

    card = await cards.draw(wrapper, stage=True)

    assert len(_controls(card)) == 1
    assert "value" in card.widgets()


async def test_on_stage_the_card_draws_no_pins(cards, graph):
    card = await cards.draw(_on_stage(graph, FloatSliderNode), stage=True)

    assert card.with_prop("data-pin-id") == []


async def test_in_the_patch_the_card_draws_a_pin_per_port_on_its_side(cards, graph):
    wrapper = _on_stage(graph, FloatSliderNode)
    max_port = _promote_max(wrapper)
    wrapper.node.props.skin = WIDGET_NODE_SKIN

    card = await cards.draw(wrapper)

    sides = {str(el.props["data-pin-id"]): el.props["data-pin-dir-x"] for el in card.pins()}
    assert sides == {"in": "-1", max_port: "-1", "value": "1"}


async def test_the_card_ignores_the_nodes_detail_in_either_view(cards, graph):
    """The canvas thins a card by its container's ``data-node-props-detail``."""
    wrapper = _on_stage(graph, FloatSliderNode)
    wrapper.node.props.skin = WIDGET_NODE_SKIN
    wrapper.node.props.detail = NodeDetail.PINS.value

    patch, stage = await cards.draw_views(wrapper)

    assert patch.container.props["data-node-props-detail"] == NodeDetail.FULL.value
    assert stage.container.props["data-node-props-detail"] == NodeDetail.FULL.value


async def test_a_menu_fed_a_value_it_does_not_list_keeps_it(cards, graph):
    """``MenuNode``: a text it is fed is sent on, even one its options do not list."""
    wrapper = _on_stage(graph, MenuNode)
    card = await cards.draw(wrapper, stage=True)
    port = wrapper.node.ports["value"]
    assert "Four" not in wrapper.node.menu.options

    with card.container.client:
        port.set_value("Four")

    assert port.get_value() == "Four"


async def test_a_menu_shows_a_fed_value_it_does_not_list(cards, graph):
    """#639: ``MenuNode`` shows a text it is fed, even one its options do not list."""
    wrapper = _on_stage(graph, MenuNode)
    card = await cards.draw(wrapper, stage=True)

    with card.container.client:
        wrapper.node.ports["value"].set_value("Four")

    assert _shown(_menu(card)) == "Four"


async def test_a_menu_lists_a_fed_value_only_while_it_is_the_value(cards, graph, user):
    """#639: a fed text the options lack is listed while it is shown, so the user can't pick it later."""
    wrapper = _on_stage(graph, MenuNode)
    card = await cards.draw(wrapper, stage=True)
    port = wrapper.node.ports["value"]

    with card.container.client:
        port.set_value("Four")
    assert _menu(card).options == ["One", "Two", "Three", "Four"]

    select = _menu(card)
    send(user, select, "update:modelValue", {"value": select.options.index("Two"), "label": "Two"})
    assert port.get_value() == "Two"
    assert _menu(card).options == ["One", "Two", "Three"]

    with card.container.client:
        port.set_value("Five")
    assert _menu(card).options == ["One", "Two", "Three", "Five"]


# =============================================================================
# The style bag
# =============================================================================


async def test_the_default_style_puts_the_label_left_of_the_control_on_a_bare_card(cards, graph):
    card = await cards.draw(_on_stage(graph, FloatSliderNode), stage=True)

    assert _face(card).props[_FACE] == "left"
    assert isinstance(_face(card), ui.row)
    assert "sf-label" in _label(card).classes
    assert any("sf-widget" in el.classes for el in _controls(card))
    assert "--hw-max-label-width" not in _face(card).style
    assert card.frame().style.get("background") == "transparent"
    assert "border" not in card.frame().style


async def test_a_node_without_a_style_bag_draws_the_default_face(cards, graph):
    """Any node may name the skin; the adder has no style bag."""
    wrapper = make_node(graph, "haybale-testing:node:AddFloatProbeNode")
    assert getattr(wrapper.node, "style", None) is None
    wrapper.node.props.stage_skin = WIDGET_NODE_SKIN

    card = await cards.draw(wrapper, stage=True)

    assert _face(card).props[_FACE] == "left"
    assert "sf-label" in _label(card).classes
    assert card.frame().style.get("background") == "transparent"


async def test_the_label_typography_reaches_the_label(cards, graph):
    wrapper = _on_stage(
        graph,
        FloatSliderNode,
        font="mono",
        font_size=20,
        bold=True,
        italic=True,
        label_color="#ff0000",
        label_align="right",
    )

    style = _label(await cards.draw(wrapper, stage=True)).style

    assert style["font-family"].startswith("ui-monospace")
    assert style["font-size"] == "20px"
    assert style["font-weight"] == "700"
    assert style["font-style"] == "italic"
    assert style["color"] == "#ff0000"
    assert style["text-align"] == "right"


async def test_the_background_and_border_reach_the_card(cards, graph):
    wrapper = _on_stage(graph, FloatSliderNode, background="#203040", border=True)

    style = (await cards.draw(wrapper, stage=True)).frame().style

    assert style["background"] == "#203040"
    assert style["border"].startswith("var(--hw-node-border-width)")


async def test_a_label_above_stacks_over_the_control(cards, graph):
    card = await cards.draw(_on_stage(graph, FloatSliderNode, label_position="above"), stage=True)

    assert _face(card).props[_FACE] == "above"
    assert isinstance(_face(card), ui.column)
    assert "sf-label" not in _label(card).classes


async def test_a_hidden_label_draws_the_control_alone(cards, graph):
    card = await cards.draw(_on_stage(graph, FloatSliderNode, label_position="hidden"), stage=True)

    assert _face(card).props[_FACE] == "hidden"
    assert card.with_prop(_LABEL) == []
    assert len(_controls(card)) == 1


@pytest.mark.parametrize("position", ["left", "above", "hidden"])
async def test_the_max_label_width_applies_only_on_the_left(cards, graph, position):
    wrapper = _on_stage(graph, FloatSliderNode, label_position=position, max_label_width=80)

    card = await cards.draw(wrapper, stage=True)

    widths = [
        el.style["--hw-max-label-width"] for el in card.elements() if "--hw-max-label-width" in el.style
    ]
    assert widths == (["80px"] if position == "left" else [])
