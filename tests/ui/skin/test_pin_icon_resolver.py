"""A skin's glyph map, and the floor beneath it.

``PinIconResolver``'s docstring is the contract a skin author writes against: a declared icon
wins, the skin's map answers next by role (``<kind>_<direction>``, with a ``_multi`` suffix
first for a pin taking several edges), a role the map omits degrades to its kind, then to
``"fallback"``. So a one-key map is a complete resolver, and no pin that draws at all is left
without a glyph. A swinglet draws a glyph of its own, keyed ``<kind>_swing`` (Q115), and takes
the inlet's declarations. A skin hands its resolver to ``render_pin`` through ``pin_icons``,
the framework's (``DEFAULT_PIN_ICONS``) unless it names its own (``BaseSkin``).

Each port is added to a real node; a test of the map asks the resolver, as ``render_pin``
does, and a test of a skin's wiring draws the skin's card. The framework's glyphs are
``PinIconResolver.ICONS``: a characterization of the shipped map, which its docstring does not
list. The glyphs of a test's own maps are its own values.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any, ClassVar

import pytest

from haybale_core.types import ARRAY, POOLED
from haywire.barn.builtin import types
from haywire.barn.builtin.types import ANNOTATION, EXEC, FLOAT, STRING
from haywire.core.types import PortSpec
from haywire.ui.skin.pin_icons import DEFAULT_PIN_ICONS, PinIconResolver
from tests.conftest import make_node
from tests.ui.skin.on_card import SKIN_PRELUDE, SkinLibrary, drop_skin_libraries, write_skin_library

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


def _port(graph: Any, spec: PortSpec) -> Any:
    """The port ``spec`` declares, added to a real node."""
    wrapper = make_node(graph, "haybale-testing:node:AddFloatProbeNode")
    wrapper.node.add(spec)
    return wrapper.node.ports[spec["kwargs"]["id"]]


class _Minimal(PinIconResolver):
    """The lazy skin author's whole file."""

    ICONS: ClassVar[dict[str, str]] = {"fallback": "hexagon"}


# =============================================================================
# The map
# =============================================================================


@pytest.mark.parametrize("direction", ["as_inlet", "as_outlet"])
def test_a_one_key_map_is_a_complete_resolver(graph, direction):
    assert _Minimal().resolve(_port(graph, getattr(FLOAT, direction)("p"))) == "hexagon"


def test_a_role_falls_back_to_its_kind(graph):
    """``data`` covers every data role the map does not name."""

    class ByKind(PinIconResolver):
        ICONS: ClassVar[dict[str, str]] = {"data": "square", "fallback": "circle"}

    assert ByKind().resolve(_port(graph, FLOAT.as_inlet("p"))) == "square"


def test_a_narrower_role_wins_over_its_kind(graph):
    class Mixed(PinIconResolver):
        ICONS: ClassVar[dict[str, str]] = {"data_in": "inlet_glyph", "data": "square", "fallback": "circle"}

    assert Mixed().resolve(_port(graph, FLOAT.as_inlet("p"))) == "inlet_glyph"
    assert Mixed().resolve(_port(graph, FLOAT.as_outlet("q"))) == "square"


def test_a_map_without_fallback_still_draws(graph):
    """A subclass cannot make a pin undrawable by forgetting a key."""

    class NoFallback(PinIconResolver):
        ICONS: ClassVar[dict[str, str]] = {}

    assert NoFallback().resolve(_port(graph, FLOAT.as_inlet("p"))) == "circle"


# =============================================================================
# Roles
# =============================================================================


def test_a_role_names_kind_and_direction(graph):
    assert DEFAULT_PIN_ICONS.role_of(_port(graph, FLOAT.as_inlet("p"))) == "data_in"


def test_a_many_link_inlet_takes_the_multi_role(graph):
    """An ``EXEC`` inlet takes every edge that triggers it."""

    class Multi(PinIconResolver):
        ICONS: ClassVar[dict[str, str]] = {"control_in_multi": "triggers", "fallback": "circle"}

    port = _port(graph, EXEC.as_inlet("p"))
    assert DEFAULT_PIN_ICONS.role_of(port) == "control_in_multi"
    assert Multi().resolve(port) == "triggers"


def test_a_multi_role_falls_back_to_its_direction(graph):
    class OnlyDirection(PinIconResolver):
        ICONS: ClassVar[dict[str, str]] = {"control_in": "inlet_glyph", "fallback": "circle"}

    assert OnlyDirection().resolve(_port(graph, EXEC.as_inlet("p"))) == "inlet_glyph"


def test_a_compound_type_takes_the_compound_kind(graph):
    port = _port(graph, ARRAY[FLOAT].as_inlet("p"))
    assert DEFAULT_PIN_ICONS.role_of(port) == "compound_in"
    assert DEFAULT_PIN_ICONS.resolve(port) == "view_day"


def test_a_pooled_inlet_takes_its_elements_multi_role(graph):
    """``POOLED[FLOAT]`` is a FLOAT pin taking many edges, not a container (#652).

    It drew ``compound_in_multi``, so the map's ``data_in_multi`` reached no pin.
    """
    port = _port(graph, POOLED[FLOAT].as_inlet("p"))
    assert DEFAULT_PIN_ICONS.role_of(port) == "data_in_multi"
    assert DEFAULT_PIN_ICONS.resolve(port) == "fiber_smart_record"


def test_a_pooled_container_keeps_the_compound_multi_role(graph):
    """The element decides the kind: each edge of ``POOLED[ARRAY[STRING]]`` delivers a container (#652)."""
    port = _port(graph, POOLED[ARRAY[STRING]].as_inlet("p"))
    assert DEFAULT_PIN_ICONS.role_of(port) == "compound_in_multi"
    assert DEFAULT_PIN_ICONS.resolve(port) == "web_stories"


def test_a_single_link_pooled_inlet_takes_its_elements_inlet_role(graph):
    port = _port(graph, POOLED[FLOAT].as_inlet("p", single_link=True))
    assert DEFAULT_PIN_ICONS.role_of(port) == "data_in"


# =============================================================================
# Swinglets
# =============================================================================


@pytest.mark.parametrize(
    ("type_name", "glyph"),
    [("FLOAT", "radio_button_checked"), ("EXEC", "join_inner"), ("CALLBACK", "swap_horiz")],
)
def test_each_kind_of_swinglet_draws_its_own_glyph(graph, type_name, glyph):
    port = _port(graph, getattr(types, type_name).as_swinglet(id="p"))
    assert DEFAULT_PIN_ICONS.resolve(port) == glyph


def test_a_swinglets_role_names_the_swing_direction(graph):
    assert DEFAULT_PIN_ICONS.role_of(_port(graph, FLOAT.as_swinglet(id="p"))) == "data_swing"


def test_a_declared_inlet_icon_is_the_swinglets(graph):
    port = _port(graph, FLOAT.as_swinglet(id="p", icon_in="from_port", icon_out="other"))
    assert DEFAULT_PIN_ICONS.resolve(port) == "from_port"


def test_a_swinglet_resolves_swing_then_kind_then_fallback(graph):
    port = _port(graph, ANNOTATION.as_swinglet(id="p"))

    class Full(PinIconResolver):
        ICONS: ClassVar[dict[str, str]] = {"annotation_swing": "a", "annotation": "b", "fallback": "c"}

    class KindOnly(PinIconResolver):
        ICONS: ClassVar[dict[str, str]] = {"annotation": "b", "fallback": "c"}

    class FallbackOnly(PinIconResolver):
        ICONS: ClassVar[dict[str, str]] = {"fallback": "c"}

    assert Full().resolve(port) == "a"
    assert KindOnly().resolve(port) == "b"
    assert FallbackOnly().resolve(port) == "c"


# =============================================================================
# A skin's map reaches its pins
# =============================================================================

SKINS = (
    SKIN_PRELUDE
    + """
from haywire.ui.skin.pin_icons import PinIconResolver


class Hexagons(PinIconResolver):
    ICONS = {"fallback": "hexagon"}


def _draw(skin, main_card, wrapper):
    with main_card.classes("node-card drag-handle zoom-pan-lod0"):
        for port in wrapper.node.get_visible_ports():
            render_pin(
                port, wrapper.node_id, pin_gutter=20, card_padding=16, pin_protrusion=0,
                pin_icons=skin.pin_icons, on_stage=False,
            )


@skin(label="Plain pins")
class PlainPinSkin(BaseSkin):
    def render(self, main_card, wrapper, *, on_stage):
        _draw(self, main_card, wrapper)


@skin(label="Hexagon pins")
class HexagonPinSkin(BaseSkin):
    pin_icons = Hexagons()

    def render(self, main_card, wrapper, *, on_stage):
        _draw(self, main_card, wrapper)
"""
)


@pytest.fixture(scope="module")
def pin_skins(tmp_path_factory: pytest.TempPathFactory, library_system: Any) -> Iterator[SkinLibrary]:
    """Two skins that draw their pins with their own ``pin_icons``: the default, and a map of their own."""
    from haywire.ui.skin.registry import SkinRegistry

    with pytest.MonkeyPatch.context() as monkeypatch:
        library = write_skin_library(
            tmp_path_factory.mktemp("pin_skins"),
            monkeypatch,
            {"pin_skins": SKINS},
            library_system.injector.get(SkinRegistry),
        )
        yield library
        drop_skin_libraries(library)


async def _glyphs(cards: Any, graph: Any, skin_key: str) -> dict[str, str]:
    wrapper = make_node(graph, "haybale-testing:node:AddFloatProbeNode")
    wrapper.node.add(FLOAT.as_inlet("declared", icon_in="from_port"))
    wrapper.node.props.skin = skin_key
    card = await cards.draw(wrapper)
    return {str(pin.props["data-pin-id"]): pin.text for pin in card.pins()}


async def test_a_skin_draws_the_framework_glyphs_unless_it_names_its_own(cards, graph, pin_skins):
    plain = await _glyphs(cards, graph, pin_skins.key("pin_skins", "PlainPinSkin"))
    hexagons = await _glyphs(cards, graph, pin_skins.key("pin_skins", "HexagonPinSkin"))

    assert plain["value_a"] == "my_location"
    assert hexagons["value_a"] == "hexagon"


async def test_a_declared_icon_survives_a_skins_map(cards, graph, pin_skins):
    hexagons = await _glyphs(cards, graph, pin_skins.key("pin_skins", "HexagonPinSkin"))
    assert hexagons["declared"] == "from_port"
