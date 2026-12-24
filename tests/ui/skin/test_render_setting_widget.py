"""``BaseSkin.render_setting_widget``: a settings field's widget on a card, writing through the card's route.

The expected behaviour is the method's docstring, ``setting_widget_model``'s and ``EditRoute``'s:
the field's own widget unless the skin names another; writes go through the card's route at level
mode ``OPERATE``, or ``EDIT`` for a field that is not operable (``operable=False``); with no route
the widget is read-only. The widget's element is stamped with the mode a write needs
(``stamp_requires``), and not stamped with no route. A promoted field's port widget and its setting
widget are two widgets of one card.

The skin is a library's, written under ``tmp_path`` and scanned into the studio's skin registry
(``on_card.write_skin_library``); it draws one field's widget, and the promoted port's widget when
asked. A card is drawn on a page as the canvas draws it, through a real ``UINode`` (``on_card.py``);
a write comes from the browser, as the widget's element reports it (``on_page.send``).
"""

from __future__ import annotations

from typing import Any

import pytest
from nicegui import ui

from haywire.barn.builtin.nodes.annotation import AnnotationNode
from haywire.barn.builtin.widget_keys import MENU_WIDGET
from haywire.core.access import LevelMode
from haywire.core.graph.editor import Editor
from haywire.core.node.promotion import promote_setting
from haywire.core.skin.fonts import FONTS
from haywire.core.types.enums import PortType
from haywire.ui.access_stamp import stamped_mode
from tests.conftest import edit_route, make_node
from tests.ui.skin.on_card import SKIN_PRELUDE, WIDGET_PRELUDE, Card, SkinLibrary
from tests.ui.widget.on_page import send, type_text

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_NOTE = AnnotationNode.class_identity.registry_key
_SETTINGS = "haybale-testing:node:SettingsProbeNode"


def _setting_skin(bag: str, field: str, *, widget_key: str | None = None, port: str | None = None) -> str:
    """A skin module that draws field ``field`` of bag ``bag``, and ``port``'s widget if given."""
    return (
        SKIN_PRELUDE
        + f"""
BAG, FIELD, KEY, PORT = {bag!r}, {field!r}, {widget_key!r}, {port!r}


@skin(label="SettingSkin")
class SettingSkin(BaseSkin):
    def render(self, main_card, wrapper, *, on_stage):
        main_card.classes("node-card drag-handle zoom-pan-lod0")
        with main_card:
            self.render_setting_widget(getattr(wrapper.node, BAG), FIELD, wrapper.node_id, widget_key=KEY)
            if PORT is not None:
                self.render_widget(wrapper.node.ports[PORT], wrapper.node_id)
"""
    )


def _skinned(graph: Any, library: SkinLibrary, node: str = _NOTE) -> Any:
    wrapper = make_node(graph, node)
    wrapper.node.props.skin = library.key("setting_skin", "SettingSkin")
    return wrapper


def _route(graph: Any, library_system: Any, mode: LevelMode) -> Any:
    """A route over the graph's level at level mode ``mode``."""
    return edit_route(Editor(graph, library_system.get_node_factory()), mode)


def _stamps(card: Card) -> list[LevelMode]:
    """The level modes the card's elements are stamped with, in page order."""
    return [mode for mode in map(stamped_mode, card.elements()) if mode is not None]


def _only[E: ui.element](card: Card, kind: type[E]) -> E:
    (element,) = [e for e in card.elements() if isinstance(e, kind)]
    return element


async def test_it_draws_the_fields_own_widget_by_default(cards, graph, skin_library):
    """The note's font declares no widget of its own: a choices field takes the menu."""
    library = skin_library({"setting_skin": _setting_skin("annotation", "font")})

    card = await cards.draw(_skinned(graph, library))

    (widget,) = card.widgets().values()
    assert type(widget).class_identity.registry_key == MENU_WIDGET


def _probe_widget() -> str:
    return (
        WIDGET_PRELUDE
        + """
@widget(description="A probe that shows a fixed text")
class ProbeWidget(BaseWidget):
    def build(self):
        return ui.label("probe")
"""
    )


async def test_a_widget_key_overrides_it(cards, graph, skin_library, widget_library):
    widgets = widget_library({"probe": _probe_widget()})
    library = skin_library(
        {"setting_skin": _setting_skin("annotation", "font", widget_key=widgets.key("probe", "ProbeWidget"))}
    )

    card = await cards.draw(_skinned(graph, library))

    (widget,) = card.widgets().values()
    assert type(widget).__name__ == "ProbeWidget"
    assert "probe" in card.labels()


@pytest.mark.parametrize(
    ("mode", "written"), [(LevelMode.VIEW, False), (LevelMode.OPERATE, True), (LevelMode.EDIT, True)]
)
async def test_an_operable_field_is_written_from_operate_on(
    cards, graph, skin_library, library_system, user, mode, written
):
    library = skin_library({"setting_skin": _setting_skin("annotation", "font")})
    wrapper = _skinned(graph, library)
    card = await cards.draw(wrapper, route=_route(graph, library_system, mode))

    send(user, _only(card, ui.select), "update:modelValue", {"value": FONTS.index("serif")})

    assert (wrapper.node.annotation.font == "serif") is written


@pytest.mark.parametrize(("mode", "written"), [(LevelMode.OPERATE, False), (LevelMode.EDIT, True)])
async def test_a_field_that_is_not_operable_is_written_in_edit_alone(
    cards, graph, skin_library, library_system, user, mode, written
):
    library = skin_library({"setting_skin": _setting_skin("annotation", "text")})
    wrapper = _skinned(graph, library)
    card = await cards.draw(wrapper, route=_route(graph, library_system, mode))

    type_text(user, _only(card, ui.input), "a note")

    assert (wrapper.node.annotation.text == "a note") is written


async def test_without_a_route_the_widget_writes_nothing(cards, graph, skin_library, user):
    library = skin_library({"setting_skin": _setting_skin("annotation", "font")})
    wrapper = _skinned(graph, library)
    card = await cards.draw(wrapper, route=None)

    send(user, _only(card, ui.select), "update:modelValue", {"value": FONTS.index("serif")})

    assert wrapper.node.annotation.font == "sans"


@pytest.mark.parametrize(("field", "stamp"), [("font", LevelMode.OPERATE), ("text", LevelMode.EDIT)])
async def test_the_widget_is_stamped_with_the_mode_its_write_needs(cards, graph, skin_library, field, stamp):
    """The note's font is operable, its text is not (``operable=False``)."""
    library = skin_library({"setting_skin": _setting_skin("annotation", field)})

    card = await cards.draw(_skinned(graph, library))

    assert _stamps(card) == [stamp]


async def test_without_a_route_the_widget_is_not_stamped(cards, graph, skin_library):
    library = skin_library({"setting_skin": _setting_skin("annotation", "font")})

    card = await cards.draw(_skinned(graph, library), route=None)

    assert _stamps(card) == []


async def test_a_promoted_fields_setting_widget_and_port_widget_are_both_the_cards(
    cards, graph, skin_library
):
    """A promoted port's id is its setting's storage key: the card keeps a widget for each draw."""
    wrapper = make_node(graph, _SETTINGS)
    before = set(wrapper.node.ports)
    promote_setting(wrapper.node, "example", "example_choices", direction=PortType.INLET)
    (port,) = set(wrapper.node.ports) - before
    library = skin_library({"setting_skin": _setting_skin("example", "example_choices", port=port)})
    wrapper.node.props.skin = library.key("setting_skin", "SettingSkin")

    card = await cards.draw(wrapper)

    assert len(card.widgets()) == 2
