"""A folded card keeps its node's layout direction, and grows to seat its pins.

The expected behaviour is ``NodeSkin._render_collapsed``'s docstring and the skin canon's rule
*Let render_pin decide the side*:

- **folding never re-sides a pin**: a top-to-bottom node folds with its inlets still on the top
  edge and its outlets on the bottom, so its wires keep running the way the graph was laid out.
  An earlier fold mapped both vertical directions onto a horizontal one: every pin moved to the
  sides, legible only by eye;
- every folded pin carries the node's direction (``data-hw-layout``), which the edge layer reads;
- **the card reserves the axis its pins stack on**, since the pin containers are out of flow: a
  horizontal fold's row is at least as tall as its taller pin column (a pin per *Pin Gutter*), a
  vertical fold's card as wide as its widest strip, ghost pin included (a pin per *Pin Column
  Width*, plus the *Card Padding* on each side). A pin that spills past the border takes its
  wires with it: the edge layer anchors on the pin's rect.

A fold draws only linked ports (``get_folded_ports``), so the node under test is wired both ways:
an unwired node folds to no pins, and every check here would pass on nothing. Its card is drawn
on a page as a canvas draws it (``on_card.py``), with the node's settings (``NodeSkinSettings``)
at their declared defaults.
"""

from __future__ import annotations

from typing import Any

import pytest

from haywire.core.types import LayoutDirection
from tests.conftest import make_edge, make_node
from tests.ui.skin.on_card import Card

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_PORT_COUNT = 4
_OPPOSITE = {"left": "right", "right": "left", "top": "bottom", "bottom": "top"}


def _wired(graph: Any) -> Any:
    """The node under test, folded, with edges on its inlets and its outlets."""
    from haybale_testing.nodes.testbed.performance_probe import PerformanceProbeNode

    key = PerformanceProbeNode.class_identity.registry_key
    wrapper = make_node(graph, key, position=(0, 0))
    peer = make_node(graph, key, position=(400, 0))
    for w in (wrapper, peer):
        w.node.ports["port_count"].set_value(_PORT_COUNT)
    graph.force_validation()

    def ports(w: Any, inlet: bool) -> list[Any]:
        return [p for p in w.node.get_visible_ports() if p.is_inlet() is inlet and not p.is_config()]

    # Inlet and outlet counts differ: pair only as far as the shorter list.
    for inlet, peer_outlet in zip(ports(wrapper, True), ports(peer, False), strict=False):
        make_edge(graph, peer.node_id, peer_outlet.id, wrapper.node_id, inlet.id)
    for outlet, peer_inlet in zip(ports(wrapper, False), ports(peer, True), strict=False):
        make_edge(graph, wrapper.node_id, outlet.id, peer.node_id, peer_inlet.id)
    graph.force_validation()
    wrapper.node.props.collapsed = True
    return wrapper


async def _folded(cards: Any, graph: Any, direction: LayoutDirection) -> Card:
    wrapper = _wired(graph)
    wrapper.node.props.layout_direction = direction.value
    card = await cards.draw(wrapper)
    directions = {el.props["data-pin-dir"] for el in card.pins()}
    assert {"inlet", "outlet"} <= directions, "the folded card draws pins in both directions"
    return card


def _by_direction(card: Card) -> tuple[list[Any], list[Any]]:
    pins = card.pins()
    return (
        [p for p in pins if p.props["data-pin-dir"] == "inlet"],
        [p for p in pins if p.props["data-pin-dir"] == "outlet"],
    )


def _px(value: str) -> int:
    return int(value.removesuffix("px"))


def _defaults() -> Any:
    from haybale_graph_editor.settings.node_skin_settings import NodeSkinSettings

    return NodeSkinSettings()


@pytest.mark.parametrize(
    ("direction", "inlet_side", "outlet_side"),
    [
        (LayoutDirection.LEFT_TO_RIGHT, "left", "right"),
        (LayoutDirection.RIGHT_TO_LEFT, "right", "left"),
        (LayoutDirection.TOP_TO_BOTTOM, "top", "bottom"),
        (LayoutDirection.BOTTOM_TO_TOP, "bottom", "top"),
    ],
)
async def test_a_folded_pin_sits_on_its_directions_edge(cards, graph, direction, inlet_side, outlet_side):
    """A pin is seated by a style key, ``{side}: -Npx``; one on the wrong axis carries the cross key."""
    card = await _folded(cards, graph, direction)

    for pin in card.pins():
        side = inlet_side if pin.props["data-pin-dir"] == "inlet" else outlet_side
        cross = {"left", "right"} if side in ("top", "bottom") else {"top", "bottom"}
        assert side in pin.style, f"a {pin.props['data-pin-dir']} pin is not on the {side} edge: {pin.style}"
        assert _OPPOSITE[side] not in pin.style
        assert cross.isdisjoint(pin.style), f"a {side} pin is also offset on the cross axis: {pin.style}"


@pytest.mark.parametrize("direction", list(LayoutDirection))
async def test_a_folded_pin_carries_the_nodes_direction(cards, graph, direction):
    card = await _folded(cards, graph, direction)

    assert {pin.props["data-hw-layout"] for pin in card.pins()} == {direction.value}


@pytest.mark.parametrize("direction", [LayoutDirection.LEFT_TO_RIGHT, LayoutDirection.RIGHT_TO_LEFT])
async def test_a_horizontal_fold_is_as_tall_as_its_taller_pin_column(cards, graph, direction):
    card = await _folded(cards, graph, direction)
    inlets, outlets = _by_direction(card)

    reserved = [_px(el.style["min-height"]) for el in card.elements() if "min-height" in el.style]

    assert reserved, "no element reserves height: the pin columns spill"
    assert max(reserved) >= max(len(inlets), len(outlets)) * _defaults().pin_gutter


@pytest.mark.parametrize("direction", [LayoutDirection.TOP_TO_BOTTOM, LayoutDirection.BOTTOM_TO_TOP])
async def test_a_vertical_fold_is_as_wide_as_its_widest_strip(cards, graph, direction):
    card = await _folded(cards, graph, direction)
    inlets, outlets = _by_direction(card)
    settings = _defaults()
    widest = max(len(inlets), len(outlets)) + 1  # the strip's ghost pin is a cell too

    reserved = [_px(el.style["min-width"]) for el in card.elements() if "min-width" in el.style]

    assert reserved, "no element reserves width: the pin strips spill sideways"
    assert max(reserved) >= widest * settings.pin_column_width + 2 * settings.card_padding
