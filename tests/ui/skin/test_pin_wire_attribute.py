"""Every pin tells the canvas its wire key, and a ghost pin says it is one.

The canvas matches a drag's two ends by ``data-pin-wire`` (``render_pin``'s docstring: the
connection layer's attributes); ``ADD`` takes any wire, which it advertises as ``*``. A ghost
pin is a drop target only, so it carries the ghost marker and no wire (``render_ghost_pin``).
Each pin is drawn on a page, as a card draws it, and read as the browser receives it.
"""

from __future__ import annotations

import pytest

from haywire.barn.builtin.types import ADD, FLOAT
from haywire.barn.builtin.wires import DataWire
from haywire.core.types import DataPort, PortType
from haywire.core.types.enums import LayoutDirection
from haywire.ui.skin.pin_render import render_ghost_pin, render_pin
from tests.ui.skin.on_card import on_page

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


def _port(type_cls) -> DataPort:
    return DataPort(
        registry_id="p",
        registry_key=type_cls.class_identity.registry_key,
        label="P",
        id="p",
        type_cls=type_cls,
        port_type=PortType.INLET,
    )


async def _pin(user, type_cls):
    return await on_page(
        user,
        lambda: render_pin(
            _port(type_cls), "node-1", pin_gutter=20, card_padding=16, pin_protrusion=0, on_stage=False
        ),
    )


async def test_a_typed_pin_carries_its_wire_types_id(user):
    props = (await _pin(user, FLOAT)).props
    assert props.get("data-pin-wire") == DataWire.id
    assert "data-pin-flow-type" not in props
    assert "data-pin-any-flow" not in props


async def test_a_bare_add_pin_carries_the_wildcard(user):
    assert (await _pin(user, ADD)).props.get("data-pin-wire") == "*"


async def test_a_ghost_pin_is_marked_and_carries_no_wire(user):
    ghost = await on_page(
        user,
        lambda: render_ghost_pin("node-1", layout=LayoutDirection.LEFT_TO_RIGHT, is_inlet=True, offset=8),
    )
    assert "data-pin-ghost" in ghost.props
    assert "data-pin-wire" not in ghost.props
