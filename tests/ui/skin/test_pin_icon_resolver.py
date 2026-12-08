"""The three tiers a pin's glyph resolves through, and the floor beneath them.

A declared icon wins, a skin's resolver answers next, and every role degrades
to ``"fallback"`` — so a one-key map is a complete resolver and no pin that
draws at all can end up without a glyph.
"""

from __future__ import annotations

import dataclasses
from typing import Any, ClassVar, cast

import pytest

from haywire.barn.builtin.types import FLOAT
from haywire.core.types import DataPort, PortType
from haywire.core.types.enums import ShowWidgetStrategy, StoreStrategy
from haywire.ui.skin.pin_icons import DEFAULT_PIN_ICONS, PinIconResolver

pytestmark = pytest.mark.unit


def _typed(**icons: str | None) -> type:
    """A FLOAT-like type whose class_identity carries *icons*."""
    identity = dataclasses.replace(FLOAT.class_identity, **cast(Any, icons))
    return type("IconType", (FLOAT,), {"class_identity": identity})


def _port(type_cls: type, port_type: PortType, **kwargs) -> DataPort:
    """A port built through the type's own factory, as the app builds one."""
    factories = {
        PortType.INLET: "as_inlet",
        PortType.OUTLET: "as_outlet",
        PortType.SWINGLET: "as_swinglet",
    }
    factory = getattr(type_cls, factories[port_type])
    spec = dict(factory(f"p_{port_type.value}")["kwargs"])
    for key in ("promoted", "port_type"):
        spec.pop(key, None)
    for field, enum in (("show_widget", ShowWidgetStrategy), ("store_strategy", StoreStrategy)):
        if field in spec and not isinstance(spec[field], enum):
            spec[field] = enum(spec[field])
    # A many-link inlet is one whose field keeps a value per source, as a pooled field does.
    pooled = kwargs.pop("pooled", False)
    spec.update(type_cls=type_cls, **kwargs)
    port = DataPort(port_type=port_type, **spec)
    if pooled:
        port._data.keeps_value_per_source = lambda: True  # type: ignore[method-assign]
    return port


_BARE = dict(icon=None, icon_in=None, icon_in_multi=None, icon_out=None, icon_out_multi=None)


class TestTierOrder:
    def test_a_declared_icon_beats_the_resolver(self):
        port = _port(_typed(icon_in="from_type"), PortType.INLET)
        assert DEFAULT_PIN_ICONS.resolve(port) == "from_type"

    def test_the_resolver_answers_when_the_type_declares_nothing(self):
        port = _port(_typed(**_BARE), PortType.INLET)
        assert DEFAULT_PIN_ICONS.resolve(port) == "my_location"

    def test_a_per_port_override_beats_both(self):
        port = _port(_typed(icon_in="from_type"), PortType.INLET, icon_in="from_port")
        assert DEFAULT_PIN_ICONS.resolve(port) == "from_port"


class TestFallbackChain:
    def test_a_role_falls_back_to_its_kind(self):
        """``data`` covers every data role the map does not name."""

        class ByKind(PinIconResolver):
            ICONS = {"data": "square", "fallback": "circle"}

        assert ByKind().resolve(_port(_typed(**_BARE), PortType.INLET)) == "square"

    def test_a_narrower_role_wins_over_its_kind(self):
        class Mixed(PinIconResolver):
            ICONS = {"data_in": "inlet_glyph", "data": "square", "fallback": "circle"}

        assert Mixed().resolve(_port(_typed(**_BARE), PortType.INLET)) == "inlet_glyph"
        assert Mixed().resolve(_port(_typed(**_BARE), PortType.OUTLET)) == "square"

    def test_a_map_without_fallback_still_draws(self):
        """A subclass cannot make a pin undrawable by forgetting a key."""

        class NoFallback(PinIconResolver):
            ICONS: ClassVar[dict[str, str]] = {}

        assert NoFallback().resolve(_port(_typed(**_BARE), PortType.INLET)) == "circle"


class TestMultiLink:
    def test_a_multi_link_inlet_takes_the_multi_role(self):
        port = _port(_typed(**_BARE), PortType.INLET, pooled=True)
        assert DEFAULT_PIN_ICONS.resolve(port) == "fiber_smart_record"


class TestRoles:
    def test_a_compound_type_takes_the_compound_kind(self):
        from haybale_core.types import ARRAY

        port = _port(ARRAY[FLOAT], PortType.INLET)
        assert DEFAULT_PIN_ICONS.role_of(port) == "compound_in"
        assert DEFAULT_PIN_ICONS.resolve(port) == "view_day"


class TestSkinWiring:
    """A skin's resolver is what its pins actually draw with."""

    def test_a_declared_icon_survives_a_skin_override(self):
        """Tier 3 is a framework guarantee, not a skin's to revoke."""
        from haywire.ui.skin.pin_render import _resolve_pin_icon

        class Minimal(PinIconResolver):
            ICONS = {"fallback": "hexagon"}

        port = _port(_typed(icon_in="from_type"), PortType.INLET)
        assert _resolve_pin_icon(port, Minimal()) == "from_type"


class TestSwinglet:
    """A swinglet draws its own glyph, keyed ``<kind>_swing`` (Q115)."""

    def test_the_role_names_the_swing_direction(self):
        port = _port(_typed(**_BARE), PortType.SWINGLET)
        assert DEFAULT_PIN_ICONS.role_of(port) == "data_swing"

    def test_a_declared_inlet_icon_is_the_swinglets(self):
        port = _port(_typed(icon_in="from_type", icon_out="other"), PortType.SWINGLET)
        assert DEFAULT_PIN_ICONS.resolve(port) == "from_type"

    def test_a_kind_without_an_entry_resolves_swing_then_kind_then_fallback(self):
        from haywire.barn.builtin.types import ANNOTATION

        port = _port(ANNOTATION, PortType.SWINGLET)

        class Full(PinIconResolver):
            ICONS = {"annotation_swing": "a", "annotation": "b", "fallback": "c"}

        class KindOnly(PinIconResolver):
            ICONS = {"annotation": "b", "fallback": "c"}

        class FallbackOnly(PinIconResolver):
            ICONS = {"fallback": "c"}

        assert Full().resolve(port) == "a"
        assert KindOnly().resolve(port) == "b"
        assert FallbackOnly().resolve(port) == "c"
