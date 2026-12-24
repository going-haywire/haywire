"""A pin must stay a NATIVE tag, and must keep looking exactly like a q-icon.

Two properties that fail silently in opposite directions, so both are pinned
here rather than left to a rendering check.

**Cost.** NiceGUI renders the whole page as ONE Vue component whose render
rebuilds a VNode for every element on every update, so the currency of studio
responsiveness is element count *and* what each element costs. `nicegui.js`
splits on the tag — ``isNativeTag(tag) ? tag : Vue.resolveComponent(tag)`` —
and a resolved component costs roughly 3x a native tag there. Pins are the
largest single population in a graph (one per port; 6,600 on the 300-node
fixture), so moving them off ``q-icon`` measured ~14% off the whole-page
update. Nothing about that is visible in a rendered card: put ``q-icon`` back
and the pin looks identical while every interaction in the studio gets slower.

**Fidelity.** The saving is only free because the markup is unchanged.
Quasar's own ``.q-icon`` rules supply the pin's box (``width``/``height: 1em``,
``content-box``) and ``.material-icons`` supplies the font, and the edge layer
reads ``getBoundingClientRect()`` off this element. Drop one of those classes
and pins keep rendering — at the wrong size, with edges landing off-centre.
"""

from __future__ import annotations

import pytest

from haywire.barn.builtin.types import FLOAT
from haywire.core.types import DataPort, LayoutDirection, PortType
from haywire.ui.skin.pin_render import render_pin
from tests.ui.skin.on_card import on_page

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_PIN_GUTTER = 20
_CARD_PADDING = 16
_PIN_PROTRUSION = 0


def _make_port(color: str = "#50b0ff") -> DataPort:
    return DataPort(
        registry_id="float",
        registry_key="haybale_core:type:float",
        label="F",
        id="p_inlet",
        type_cls=FLOAT,
        port_type=PortType.INLET,
        color=color,
    )


async def _pin(user, color: str = "#50b0ff"):
    """An inlet's pin, drawn on a page."""
    return await on_page(user, lambda: _render(_make_port(color)))


def _render(port):
    return render_pin(
        port,
        "node-1",
        layout=LayoutDirection.LEFT_TO_RIGHT,
        pin_gutter=_PIN_GUTTER,
        card_padding=_CARD_PADDING,
        pin_protrusion=_PIN_PROTRUSION,
        on_stage=False,
    )


async def test_pin_is_a_native_tag(user):
    """`i`, not `q-icon` — the whole point. See this module's docstring."""
    assert (await _pin(user)).tag == "i"


async def test_pin_keeps_the_q_icon_markup(user):
    """Same classes, glyph and aria as the q-icon it replaced."""
    el = await _pin(user)
    classes = set(el.classes)
    assert {"q-icon", "notranslate", "material-icons"} <= classes, (
        "Quasar's .q-icon supplies the pin's box and .material-icons its font; "
        f"missing from {sorted(classes)}"
    )
    assert {"port", "connection-pin", "zoom-pan-lod0"} <= classes
    # the glyph is a Material ligature carried as the element's text
    assert el.text
    assert el.props["aria-hidden"] == "true"


async def test_size_and_hex_colour_become_inline_style(user):
    """`q-icon`'s size/color props mean nothing on a native tag."""
    el = await _pin(user)
    assert el.style["font-size"] == f"{_PIN_GUTTER}px"
    assert el.style["color"] == "#50b0ff"
    # a leftover Quasar prop would be inert but misleading
    assert "size" not in el.props
    assert "color" not in el.props


async def test_palette_colour_becomes_a_text_class(user):
    """Mirrors NiceGUI's TextColorElement: a palette name is a class, not a style."""
    el = await _pin(user, color="primary")
    assert "text-primary" in el.classes
    assert "color" not in el.style
