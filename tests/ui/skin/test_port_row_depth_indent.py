"""A port inside a fold indents its row's content, never its pin; the step is the user's *Fold Indent*.

The expected behaviour is ``NodeSkin``'s docstrings (``_content_inset``, ``_config_indent``,
``_render_port_horizontal``) and ``NodeSkinSettings``:

- a pin is placed by an offset computed from the card padding, which assumes its row starts at
  the card edge; indenting the whole row would move the pin off the border once per level. So a
  nested inlet's row keeps its pin column (*Pin Gutter* wide), and only its content column steps
  in: *Content Gap* plus one *Fold Indent* per level;
- a config row has no pin, so its whole row indents: *Pin Gutter* plus *Content Gap* (never
  below 0), plus one *Fold Indent* per level;
- *Fold Indent* is a setting of the node skin (``ui.node.skin.fold_indent``); a card
  drawn after the user changes it uses the new value, and 0 draws a flat card.

The node's card is drawn on a page as a canvas draws it (``on_card.py``). A test that changes a
setting writes it to the studio's settings registry, as the settings panel does, and resets it.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Any

import pytest

from haywire.barn.builtin.types import FLOAT
from tests.conftest import make_node
from tests.ui.skin.on_card import Card

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_NAMESPACE = "ui.node.skin"


@pytest.fixture
def skin_setting(library_system: Any) -> Iterator[Callable[[str, int], None]]:
    """Set a node-skin setting for the rest of the test, as the settings panel does."""
    registry = library_system.get_settings_registry()
    written: list[str] = []

    def write(name: str, value: int) -> None:
        key = f"{_NAMESPACE}.{name}"
        registry.set_global(key, value)
        written.append(key)

    yield write
    for key in written:
        registry.reset_global(key)


def _settings() -> Any:
    from haybale_graph_editor.settings.node_skin_settings import NodeSkinSettings

    return NodeSkinSettings()


def _node(graph: Any) -> Any:
    """A node with an inlet and a config at the top level, and one of each inside a fold."""
    wrapper = make_node(graph, "haybale-testing:node:AddFloatProbeNode")
    node = wrapper.node
    node.add(FLOAT.as_inlet("top_in", label="Top In"))
    node.add(FLOAT.as_config("top_cfg", label="Top Cfg"))
    with node.fold("Inlets"):
        node.add(FLOAT.as_inlet("deep_in", label="Deep In"))
    with node.fold("Configs"):
        node.add(FLOAT.as_config("deep_cfg", label="Deep Cfg"))
    return wrapper


def _row(card: Card, label: str) -> Any:
    """The element a port's label sits in: an inlet's content column, a config's row."""
    (el,) = [el for el in card.elements() if getattr(el, "text", None) == label]
    assert el.parent_slot is not None
    return el.parent_slot.parent


def _px(value: str) -> int:
    return int(value.removesuffix("px"))


def _content_inset(card: Card, label: str) -> int:
    return _px(_row(card, label).style["margin-left"])


def _pin_column(card: Card, label: str) -> str:
    """The grid columns of an inlet's row: its pin column first."""
    content = _row(card, label)
    assert content.parent_slot is not None
    return str(content.parent_slot.parent.style["grid-template-columns"])


def _config_indent(card: Card, label: str) -> int:
    return _px(_row(card, label).style["padding-left"])


async def test_a_nested_inlet_steps_its_content_in_by_the_fold_indent(cards, graph):
    settings = _settings()

    card = await cards.draw(_node(graph))

    assert _content_inset(card, "Top In") == settings.content_gap
    assert _content_inset(card, "Deep In") == settings.content_gap + settings.fold_indent


async def test_a_nested_inlet_keeps_its_pin_column(cards, graph):
    card = await cards.draw(_node(graph))

    gutter = f"{_settings().pin_gutter}px 1fr"
    assert _pin_column(card, "Deep In") == _pin_column(card, "Top In") == gutter


async def test_a_nested_config_indents_its_row_by_the_fold_indent(cards, graph):
    settings = _settings()
    base = max(0, settings.pin_gutter + settings.content_gap)

    card = await cards.draw(_node(graph))

    assert _config_indent(card, "Top Cfg") == base
    assert _config_indent(card, "Deep Cfg") == base + settings.fold_indent


async def test_a_card_drawn_after_the_settings_change_uses_them(cards, graph, skin_setting):
    skin_setting("fold_indent", 20)
    skin_setting("content_gap", 9)
    skin_setting("pin_gutter", 30)

    card = await cards.draw(_node(graph))

    assert _content_inset(card, "Deep In") == 29
    assert _config_indent(card, "Top Cfg") == 39
    assert _config_indent(card, "Deep Cfg") == 59


async def test_a_zero_fold_indent_draws_a_flat_card(cards, graph, skin_setting):
    skin_setting("fold_indent", 0)

    card = await cards.draw(_node(graph))

    assert _content_inset(card, "Deep In") == _content_inset(card, "Top In")
    assert _config_indent(card, "Deep Cfg") == _config_indent(card, "Top Cfg")


def test_the_fold_indent_is_a_setting_of_the_node_skin(library_system):
    """The user tunes it in the node skin's settings, as every other geometry value."""
    registry = library_system.get_settings_registry()

    assert registry.has_definition(f"{_NAMESPACE}.fold_indent")


async def test_a_config_row_never_indents_left_of_the_card_padding(cards, graph, skin_setting):
    """A *Content Gap* deeper than the *Pin Gutter* would pull a pinless row past the padding."""
    skin_setting("pin_gutter", 12)
    skin_setting("content_gap", -20)

    card = await cards.draw(_node(graph))

    assert _config_indent(card, "Top Cfg") == 0
    assert _config_indent(card, "Deep Cfg") == _settings().fold_indent
