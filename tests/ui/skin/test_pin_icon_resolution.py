"""Every icon field a data type declares reaches the pin that draws it.

``@type`` takes five (``DataTypeIdentity`` and the decorator's docstring): ``icon``, the pin of
every direction that names none of its own; ``icon_in`` and ``icon_out``; and ``icon_in_multi``
and ``icon_out_multi``, for a pin that takes several edges, each ``icon_in`` or ``icon_out`` when
omitted. A port may override them (``as_inlet(icon_in=...)``). A declared glyph wins over the
skin's map (``PinIconResolver``). A field nothing reads fails silently: the pin draws the
framework default and the declaration looks honoured.

The types are declared with ``@type`` in a library of their own, written under a temporary
folder and scanned into the studio's type registry once for the file. Each port is added to a
real node, and its pin drawn on a page by ``render_pin`` (``on_card.on_page``): the glyph is
the pin's text, as the browser draws it.

A many-link inlet is a control one, an ``EXEC`` inlet, which takes every edge
(``takes_many_links``), or a data one as ``POOLED[T]``, which draws ``T``'s glyphs (#652). A data
outlet takes many unless ``single_link``.

The glyphs a type declares are this file's own values. The framework's glyphs (``my_location``,
``circle``) are ``PinIconResolver.ICONS``, and ``ADD``'s are its declaration (``add.py``).
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

from haybale_core.types import POOLED
from haywire.barn.builtin.types import ADD, FLOAT, INT, OPTIONAL, STRING
from haywire.core.types import PortSpec
from haywire.core.types.registry import TypeRegistry
from haywire.ui.skin.pin_render import PinGlyph, render_pin
from tests.conftest import make_node
from tests.ui.skin.on_card import SkinLibrary, drop_skin_libraries, on_page, write_skin_library

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

TYPES = """\
from haybale_core.types import POOLED
from haywire.api import type
from haywire.barn.builtin.types import EXEC, FLOAT


@type(hidden=True, icon_in="my_inlet")
class ICON_IN(FLOAT):
    pass


@type(hidden=True, icon_in="my_inlet", icon_in_multi="my_inlets")
class ICON_IN_MULTI(FLOAT):
    pass


POOLED_ICON_IN_MULTI = POOLED[ICON_IN_MULTI]


@type(hidden=True, icon_out="my_outlet")
class ICON_OUT(FLOAT):
    pass


@type(hidden=True, icon_out="general", icon_out_multi="specific")
class ICON_OUT_MULTI(FLOAT):
    pass


@type(hidden=True, icon="one_icon")
class ICON_SHARED(FLOAT):
    pass


@type(hidden=True, icon="wide", icon_out="narrow")
class ICON_WIDE_NARROW(FLOAT):
    pass


@type(hidden=True, icon_in="my_trigger", icon_in_multi="my_triggers")
class TRIGGER_MULTI(EXEC):
    pass


@type(hidden=True, icon_in="my_trigger")
class TRIGGER_IN(EXEC):
    pass


@type(hidden=True, icon="wide_trigger")
class TRIGGER_SHARED(EXEC):
    pass
"""


@pytest.fixture(scope="module")
def types(tmp_path_factory: pytest.TempPathFactory, library_system: Any) -> Iterator[Any]:
    """The file's types, declared in a library of their own and registered once for the file."""
    with pytest.MonkeyPatch.context() as monkeypatch:
        library: SkinLibrary = write_skin_library(
            tmp_path_factory.mktemp("icon_types"),
            monkeypatch,
            {"icon_types": TYPES},
            library_system.injector.get(TypeRegistry),
            "types",
        )
        yield library.module("icon_types")
        drop_skin_libraries(library)


async def _glyph(user: Any, graph: Any, spec: PortSpec) -> str:
    """The glyph the pin of the port ``spec`` declares draws, the port added to a real node."""
    wrapper = make_node(graph, "haybale-testing:node:AddFloatProbeNode")
    wrapper.node.add(spec)
    port = wrapper.node.ports[spec["kwargs"]["id"]]
    pin = await on_page(
        user,
        lambda: render_pin(
            port, wrapper.node_id, pin_gutter=20, card_padding=16, pin_protrusion=0, on_stage=False
        ),
    )
    assert isinstance(pin, PinGlyph), "the port draws no pin"
    return pin.text


async def test_a_data_inlet_draws_icon_in(user, graph, types):
    assert await _glyph(user, graph, types.ICON_IN.as_inlet("p")) == "my_inlet"


async def test_a_many_link_inlet_draws_icon_in_multi(user, graph, types):
    assert await _glyph(user, graph, types.TRIGGER_MULTI.as_inlet("p")) == "my_triggers"


async def test_a_many_link_inlet_falls_back_to_icon_in(user, graph, types):
    """Each step falls through to the next-widest one that is declared."""
    assert await _glyph(user, graph, types.TRIGGER_IN.as_inlet("p")) == "my_trigger"


async def test_a_pooled_inlet_draws_its_elements_icon_in_multi(user, graph, types):
    """A data type's ``icon_in_multi`` reached no pin: a pooled inlet drew ``POOLED``'s glyph (#652)."""
    assert await _glyph(user, graph, types.POOLED_ICON_IN_MULTI.as_inlet("p")) == "my_inlets"


async def test_a_pooled_inlet_of_a_type_declaring_no_icon_draws_data_in_multi(user, graph):
    """``FLOAT`` declares none: the map's many-edge data glyph, not the container's (#652)."""
    assert await _glyph(user, graph, POOLED[FLOAT].as_inlet("p")) == "fiber_smart_record"


async def test_a_per_port_override_beats_a_pooled_inlets_element(user, graph, types):
    spec = types.POOLED_ICON_IN_MULTI.as_inlet("p", icon_in_multi="from_port")
    assert await _glyph(user, graph, spec) == "from_port"


async def test_a_data_outlet_draws_icon_out(user, graph, types):
    """The regression: outlets read icon_out_multi only, so icon_out was dead."""
    assert await _glyph(user, graph, types.ICON_OUT.as_outlet("p")) == "my_outlet"


async def test_icon_out_multi_wins_on_a_many_link_outlet(user, graph, types):
    assert await _glyph(user, graph, types.ICON_OUT_MULTI.as_outlet("p")) == "specific"


async def test_icon_out_multi_is_ignored_on_a_single_link_outlet(user, graph, types):
    """The _multi step applies only while the pin accepts several links."""
    spec = types.ICON_OUT_MULTI.as_outlet("p", single_link=True)
    assert await _glyph(user, graph, spec) == "general"


@pytest.mark.parametrize("direction", ["as_inlet", "as_outlet"])
async def test_the_icon_shorthand_reaches_both_directions(user, graph, types, direction):
    """``icon=`` is the widest step, used when nothing narrower is declared."""
    assert await _glyph(user, graph, getattr(types.ICON_SHARED, direction)("p")) == "one_icon"


async def test_the_icon_shorthand_reaches_a_many_link_inlet(user, graph, types):
    """``icon_in_multi`` inherits ``icon_in``, which inherits ``icon``."""
    assert await _glyph(user, graph, types.TRIGGER_SHARED.as_inlet("p")) == "wide_trigger"


async def test_a_narrower_field_is_not_shadowed_by_the_icon_shorthand(user, graph, types):
    """``icon=`` reaches a _multi field only through its own direction.

    Inheriting it directly would let the widest value win on the narrowest pin: a type declaring
    icon= plus icon_out= would lose icon_out on its many-link outlets, which is every data outlet.
    """
    assert await _glyph(user, graph, types.ICON_WIDE_NARROW.as_outlet("p")) == "narrow"
    # The shorthand still covers the direction that declared nothing.
    assert await _glyph(user, graph, types.ICON_WIDE_NARROW.as_inlet("q")) == "wide"


@pytest.mark.parametrize(("direction", "glyph"), [("as_inlet", "my_location"), ("as_outlet", "circle")])
async def test_a_type_declaring_no_icon_draws_the_framework_glyph(user, graph, direction, glyph):
    """``FLOAT`` declares none; the skin's map answers (``PinIconResolver.ICONS``)."""
    assert await _glyph(user, graph, getattr(FLOAT, direction)("p")) == glyph


async def test_a_per_port_override_beats_the_type(user, graph, types):
    """``as_inlet(icon_in=...)`` overrides the type, like ``color=`` already does."""
    assert await _glyph(user, graph, types.ICON_IN.as_inlet("p", icon_in="from_port")) == "from_port"


@pytest.mark.parametrize(
    ("direction", "glyph"), [("as_inlet", "add_circle_outline"), ("as_outlet", "add_circle")]
)
async def test_a_parameterized_type_keeps_its_own_glyph(user, graph, direction, glyph):
    """``ADD[STRING]`` is an ADD pin that carries STRING, and must look like one.

    Its stored type is ``STRING``, the seam that lets the adapter layer treat it as an ordinary
    STRING sink; drawing the stored type's glyph would lose the affordance that tells the user the
    pin grows.
    """
    assert await _glyph(user, graph, getattr(ADD[STRING], direction)("p")) == glyph


@pytest.mark.parametrize(("direction", "glyph"), [("as_inlet", "my_location"), ("as_outlet", "circle")])
async def test_a_wrapper_type_draws_as_its_element(user, graph, direction, glyph):
    """``OPTIONAL[INT]`` declares no icon of its own, so it draws INT's pin (ADR 0033)."""
    assert await _glyph(user, graph, getattr(OPTIONAL[INT], direction)("p")) == glyph
