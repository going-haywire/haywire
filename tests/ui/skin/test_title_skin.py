"""The skin canon's example, the title skin: the card contract, the title, and a pin per port on its side.

``docs/components/skins/skin-canon.md`` is the contract: ``TitleSkin`` (registry key
``haybale-testing:skin:TitleSkin``, hidden from the studio's pickers) draws a node as its title,
with its pins on the card's edges, always left to right; the card keeps ``node-card``,
``zoom-pan-lod0`` and ``drag-handle``. ``EdgeLinkProbeNode`` has inlets and outlets of every
wire, so each side is drawn. The card is drawn as the canvas draws it (``on_card.py``).
"""

from __future__ import annotations

from typing import Any

import pytest

from haybale_testing.nodes.testbed.edge_link_probe import EdgeLinkProbeNode
from haybale_testing.skins.title_skin import TitleSkin
from haywire.ui.skin.registry import SkinRegistry
from tests.conftest import make_node

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

KEY = "haybale-testing:skin:TitleSkin"


@pytest.fixture
async def card(cards: Any, graph: Any) -> Any:
    wrapper = make_node(graph, EdgeLinkProbeNode.class_identity.registry_key)
    wrapper.node.props.skin = KEY
    return await cards.draw(wrapper)


def test_the_skin_is_registered_and_hidden_from_the_pickers(library_system):
    registry = library_system.injector.get(SkinRegistry)
    assert registry.get(KEY) is TitleSkin
    assert KEY not in registry.list_visible_names()


async def test_the_card_keeps_the_canvas_contract(card):
    assert {"drag-handle", "zoom-pan-lod0"} <= set(card.frame().classes)


async def test_the_card_shows_the_node_title_alone(card):
    """A title skin's card is its title: no port label, which the default card would draw."""
    assert card.labels() == [card.wrapper.node.display_label]


async def test_every_pinned_port_gets_a_pin_on_its_side(card):
    """Left to right: an inlet's edge leaves to the left, an outlet's to the right."""
    expected = {
        port.id: "-1" if port.is_inlet() else "1"
        for port in card.wrapper.node.get_visible_ports()
        if port.has_pin()
    }
    drawn = {str(pin.props["data-pin-id"]): str(pin.props["data-pin-dir-x"]) for pin in card.pins()}

    assert set(expected.values()) == {"-1", "1"}
    assert drawn == expected
