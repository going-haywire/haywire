"""A widget with a route carries a level-mode stamp, derived from its model; a routeless one none.

The expected behaviour is ``stamp_requires``' docstring, ``WidgetFactory.render_widget``'s (the
element is stamped with the model's ``requires`` when that is not ``None``), ``required_mode``'s
(a card widget needs ``OPERATE``, or ``EDIT`` for a port that is not operable), ``EditRoute``'s (a
panel writes at ``EDIT``), ADR 0060 (a row menu's writers carry the stamp) and
``add_pin_tooltip``'s (a pin with a tooltip is readable in every mode).

A card is drawn on a page as the canvas draws it, through the studio's ``SkinFactory`` and a real
``UINode`` (``on_card.py``), with its default skin. A panel form is drawn on a page
(``on_form.draw_form``) with the panel folder's real session context (``ctx``): ``render_settings``
reads the session's settings registry and the principal's tier from it.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest
from nicegui import ui

from haywire.barn.builtin.types import EXEC, FLOAT
from haywire.barn.builtin.widget_keys import NUMBER_WIDGET
from haywire.core.access import LevelMode
from haywire.core.graph.editor import Editor
from haywire.ui.access_stamp import REQUIRES_CLASS, stamp_requires, stamped_mode
from haywire.ui.panel.render_utils import render_settings
from haywire.ui.skin.pin_render import add_pin_tooltip
from tests.conftest import edit_route, make_node
from tests.ui.panel.conftest import ctx, studio  # noqa: F401  # the panel folder's real session context
from tests.ui.panel.on_form import draw_form
from tests.ui.skin.on_card import PIN, SKIN_PRELUDE, Card, SkinLibrary, on_page

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_ADD = "haybale-testing:node:AddFloatProbeNode"
_SETTINGS_NODE = "haybale-testing:node:SettingsProbeNode"
_REPO = Path(__file__).resolve().parents[3]
_DOCS = "data-hw-node-docs"  # the node's docs icon, readable in every mode


def _widget_stamps(card: Card) -> dict[LevelMode, int]:
    """How many elements carry each stamp, pins and the docs icon (both always ``view``) left out."""
    stamps: dict[LevelMode, int] = {}
    for element in card.elements():
        mode = stamped_mode(element)
        if mode is not None and PIN not in element.props and _DOCS not in element.props:
            stamps[mode] = stamps.get(mode, 0) + 1
    return stamps


def _with_locked_gain(graph: Any) -> Any:
    """The adder with one more config port, ``gain``, that is not operable."""
    wrapper = make_node(graph, _ADD)
    wrapper.node.add(FLOAT.as_config("gain", default=1.0, operable=False, widget_key=NUMBER_WIDGET))
    return wrapper


async def test_an_operable_card_widget_requires_operate(cards, graph):
    card = await cards.draw(make_node(graph, _ADD))

    stamps = _widget_stamps(card)
    assert stamps.get(LevelMode.OPERATE)
    assert LevelMode.EDIT not in stamps


async def test_a_card_widget_that_is_not_operable_requires_edit(cards, graph):
    card = await cards.draw(_with_locked_gain(graph))

    stamps = _widget_stamps(card)
    assert stamps.get(LevelMode.EDIT) == 1
    assert stamps.get(LevelMode.OPERATE)


async def test_a_card_without_a_route_stamps_no_widget(cards, graph):
    card = await cards.draw(_with_locked_gain(graph), route=None)

    assert _widget_stamps(card) == {}


async def test_every_pin_of_a_card_is_readable_in_every_mode(cards, graph):
    card = await cards.draw(make_node(graph, _ADD))

    assert card.pins()
    assert {stamped_mode(pin) for pin in card.pins()} == {LevelMode.VIEW}


def _bare_skin() -> str:
    return (
        SKIN_PRELUDE
        + """
@skin(label="BareSkin")
class BareSkin(BaseSkin):
    def render(self, main_card, wrapper, *, on_stage):
        main_card.classes("node-card drag-handle zoom-pan-lod0")
        with main_card:
            drawn = self.render_widget(wrapper.node.ports["bare"], wrapper.node_id)
            ui.label("nothing drawn" if drawn is None else "drawn")
"""
    )


async def test_a_port_without_a_widget_draws_none(cards, graph, skin_library):
    library: SkinLibrary = skin_library({"bare_skin": _bare_skin()})
    wrapper = make_node(graph, _ADD)
    wrapper.node.add(EXEC.as_inlet("bare", label="Bare"))  # a control port has no widget
    wrapper.node.props.skin = library.key("bare_skin", "BareSkin")

    card = await cards.draw(wrapper)

    assert card.labels() == ["nothing drawn"]
    assert card.widgets() == {}


def _field_cells(form: Any) -> list[ui.element]:
    return [e for e in form.box.descendants() if "sf-widget" in e.classes]


async def test_a_panel_settings_widget_requires_edit(user, graph, library_system, ctx):  # noqa: F811
    node: Any = make_node(graph, _SETTINGS_NODE).node
    bag = node.example
    route = edit_route(Editor(graph, library_system.get_node_factory()))

    form = await draw_form(user, lambda: render_settings(ctx, bag, route=route))

    stamped = [e for e in form.box.descendants() if stamped_mode(e) is not None]
    assert {stamped_mode(e) for e in stamped} == {LevelMode.EDIT}
    # The row menu's writers carry the stamp too (ADR 0060); everything else stamped is a field cell.
    menu_items = {
        item for e in form.box.descendants() if "data-row-menu" in e.props for item in e.descendants()
    }
    cells = _field_cells(form)
    assert all(e in cells or e in menu_items for e in stamped)
    assert any(e in cells for e in stamped)


async def test_a_panel_without_a_route_stamps_nothing(user, graph, ctx):  # noqa: F811
    node: Any = make_node(graph, _SETTINGS_NODE).node
    bag = node.example

    form = await draw_form(user, lambda: render_settings(ctx, bag, route=None))

    assert _field_cells(form)
    assert not any(stamped_mode(e) is not None for e in form.box.descendants())


async def test_a_stamp_requires_edit_by_default(user):
    element = await on_page(user, lambda: ui.element("div"))

    stamp_requires(element)

    assert stamped_mode(element) is LevelMode.EDIT
    assert REQUIRES_CLASS in element.classes


async def test_a_second_stamp_replaces_the_first(user):
    """The canvas gates on the stamp's classes (``hw-requires-<mode>``): one mode class is left."""
    element = await on_page(user, lambda: ui.element("div"))

    stamp_requires(element, LevelMode.VIEW)
    stamp_requires(element, LevelMode.OPERATE)

    assert stamped_mode(element) is LevelMode.OPERATE
    assert [c for c in element.classes if c.startswith(f"{REQUIRES_CLASS}-")] == ["hw-requires-operate"]


async def test_a_separate_tooltip_trigger_keeps_its_own_rule(user, graph):
    port = make_node(graph, _ADD).node.ports["value_a"]
    host, trigger = await on_page(user, lambda: (ui.element("div"), ui.element("div")))

    add_pin_tooltip(host, port, trigger_el=trigger)

    assert stamped_mode(host) is None
    assert stamped_mode(trigger) is None


def test_no_old_marker_remains() -> None:
    """The old markers are gone everywhere: an element still carrying one would not be gated.

    A scan for an invariant of the whole tree (CS-V2): the gate reads the stamp's classes alone.
    """
    result = subprocess.run(
        ["git", "grep", "-nE", "data-hw-(readable|operable|requires)", "--", "packages", "barn", "tests"],
        capture_output=True,
        cwd=_REPO,
    )
    # git grep exits 0 on a match, 1 on none, 128 on error: only 1 proves the marker is gone.
    assert result.returncode == 1, result.stdout.decode() + result.stderr.decode()
    assert not result.stdout, result.stdout.decode()
