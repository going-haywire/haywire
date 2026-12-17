"""A card takes its size and colours from its settings, restyled in place: not redrawn, not clipped.

A manual size is a minimum, so content that needs more room still gets it and no pin or edge is
cut off. A colour or a node theme is written on the card's slot beside the size, in one write
that replaces the last, so a value taken away leaves nothing behind. Neither redraws the card: a
redraw would lose the widget being typed into, and a measured size written back would loop.

A real graph editor (``tests/graph_editor/real_editor.py``) draws the card; a test writes the
node's settings as the Properties editor does and reads the card's slot on the page.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.graph_editor.real_editor import OpenGraph, canvas_of, open_graph_editor
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_ADD = "haybale-testing:node:AddFloatProbeNode"
_THEME = "haybale-testing:theme:TestNodeTheme"  # a node theme; every token it declares is its own
_AXES = {
    "manual": ("min-width", "min-height"),
    "manual_width": ("min-width",),
    "manual_height": ("min-height",),
}
_MINIMUMS = {"min-width": "300px", "min-height": "180px"}  # what ``_sized`` sets


async def _opened(user: Any, studio: Any, prepare: Any = None) -> OpenGraph:
    """An editor on one node, its card on the canvas."""
    opened = await open_graph_editor(user, studio, nodes=[_ADD], prepare=prepare)
    assert await eventually(lambda: _card(user, opened) is not None), "the canvas has mounted the card"
    return opened


def _card(user: Any, opened: OpenGraph) -> Any:
    node = opened.nodes[0]
    return next((el for el in canvas_of(user).descendants() if el.props.get("data-node-id") == node), None)


def _slot(user: Any, opened: OpenGraph) -> Any:
    """The element the card's skin is drawn in, which carries its size and colours."""
    (slot,) = [el for el in _card(user, opened).descendants() if "ui-node-slot" in el.classes]
    return slot


def _drawn(user: Any, opened: OpenGraph) -> list[int]:
    """The ids of the card's elements: a redraw makes new ones."""
    return [el.id for el in _card(user, opened).descendants()]


def _pins(user: Any, opened: OpenGraph) -> set[str]:
    """The pins the card shows: none once a render has failed and left its slot empty."""
    return {el.props["data-pin-id"] for el in _slot(user, opened).descendants() if "data-pin-id" in el.props}


def _theme_vars(user: Any, opened: OpenGraph) -> set[str]:
    return {name for name in _slot(user, opened).style if name.startswith("--hw-node")}


def _props(opened: OpenGraph) -> Any:
    return opened.entry.graph.get_node_wrapper(opened.nodes[0]).node.props


def _sized(opened: OpenGraph, mode: str) -> None:
    props = _props(opened)
    props.width = 300
    props.height = 180
    props.size_adapt = mode


@pytest.mark.parametrize("mode", ["manual", "manual_width", "manual_height", "auto"])
async def test_a_size_mode_sets_a_minimum_on_its_own_axes_and_nothing_else(studio_user, studio, mode):
    """No hard width or height and no overflow rule: a manual size never clips the card's pins."""
    opened = await _opened(studio_user, studio)
    _sized(opened, "manual")  # the mode before: each mode replaces what the last one wrote

    _sized(opened, mode)

    slot = _slot(studio_user, opened)
    assert dict(slot.style) == {axis: _MINIMUMS[axis] for axis in _AXES.get(mode, ())}
    assert slot.props["data-node-props-size-adapt"] == mode, "the canvas's size observer skips a manual axis"


async def test_a_size_change_restyles_the_card_without_redrawing_it(studio_user, studio):
    opened = await _opened(studio_user, studio)
    _sized(opened, "manual")
    drawn = _drawn(studio_user, opened)

    _props(opened).width = 260
    assert _slot(studio_user, opened).style == {"min-width": "260px", "min-height": "180px"}
    _props(opened).height = 120
    assert _slot(studio_user, opened).style == {"min-width": "260px", "min-height": "120px"}

    assert _drawn(studio_user, opened) == drawn


@pytest.mark.parametrize("empty", [None, ""])
async def test_a_colour_paints_the_card_and_an_empty_one_takes_the_paint_off(studio_user, studio, empty):
    opened = await _opened(studio_user, studio)

    _props(opened).color_override = "#ff0000ff"
    assert _slot(studio_user, opened).style.get("--hw-node-bg") == "#ff0000ff"

    _props(opened).color_override = empty
    assert "--hw-node-bg" not in _slot(studio_user, opened).style


async def test_a_colour_change_restyles_the_card_without_redrawing_it(studio_user, studio):
    """A redraw would destroy the colour field the Properties editor is typing into."""
    opened = await _opened(studio_user, studio)
    drawn = _drawn(studio_user, opened)

    _props(opened).color_override = "#00ff00ff"

    assert _slot(studio_user, opened).style.get("--hw-node-bg") == "#00ff00ff"
    assert _drawn(studio_user, opened) == drawn


async def test_a_node_theme_of_its_own_colours_the_card(studio_user, studio):
    opened = await _opened(studio_user, studio)

    _props(opened).node_theme = _THEME

    assert _theme_vars(studio_user, opened), "the theme's tokens are on the card"


async def test_a_node_theme_the_graph_already_has_writes_nothing_on_the_card(studio_user, studio):
    """The graph's theme reaches the card from above; writing it again on each of 200 cards is waste."""
    opened = await _opened(studio_user, studio)

    opened.entry.graph.props.node_theme = _THEME

    assert _props(opened).node_theme == _THEME, "the node follows the graph's theme"
    assert _slot(studio_user, opened).style == {}


async def test_a_node_theme_that_names_no_theme_colours_nothing_and_the_card_stays(studio_user, studio):
    """The tier above shows through; a bad key, set or saved, must not take the card down."""

    def saved_with_a_bad_theme(entry: Any) -> None:
        (wrapper,) = entry.graph.node_wrappers.values()
        wrapper.node.props.node_theme = "no:such:theme"

    opened = await _opened(studio_user, studio, prepare=saved_with_a_bad_theme)
    assert _pins(studio_user, opened), "the card drew"
    assert _theme_vars(studio_user, opened) == set()

    _props(opened).node_theme = "no:such:theme:either"

    assert _theme_vars(studio_user, opened) == set()
    assert _props(opened).node_theme == "no:such:theme:either"
    assert _pins(studio_user, opened)
