"""The detail axes change what the default skins' cards carry, and folding changes what they build.

ADR 0032 (its *Superseded* section, the 2026-09 CSS-filter redesign) and the skin canon are the
contract: *Detail only hides, collapse decides what is built*. Every rank builds the same
elements; what a rank changes is which ``.hw-detail-*`` class an element carries, which
canvas.vue's ``[data-node-props-detail]`` rules match. A folded card builds less, whatever the
rank. Every card keeps ``node-card`` and ``zoom-pan-lod0``, which the canvas keys on. A comment
shows as a badge, emptiness its only visibility rule, drawn on a folded card too: there the
comment is often the only thing saying why the node exists. ADR 0032 retired ``condensed`` and
``show_comment``, which were declared and never read.

``PerformanceProbeNode`` with three generated ports draws unlinked FLOAT inlets with number
widgets and labels: the case the ranks are about (an outlet draws no widget at any rank). Its
card is drawn as the canvas draws it (``on_card.py``), with the stacked skin (the default) and
the split skin (the reference an author copies, with a layout of its own). A change of rank or
fold redraws the card in place, as the canvas does on a change of a redraw field.
"""

from __future__ import annotations

from typing import Any

import pytest
from nicegui import ui

from haybale_graph_editor.skins.split_skin import SplitNodeSkin
from haybale_graph_editor.skins.stacked_skin import StackedNodeSkin
from haywire.api import settings_fields
from haywire.core.node.properties import NodeProperties
from haywire.core.types import NodeDetail
from haywire.ui import elements as hui
from tests.conftest import make_node
from tests.ui.skin.on_card import Card

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

SKINS = {"stacked": StackedNodeSkin, "split": SplitNodeSkin}


@pytest.fixture(params=list(SKINS))
async def card(request: pytest.FixtureRequest, cards: Any, graph: Any) -> Card:
    """The probe's card, drawn with each default skin."""
    wrapper = make_node(graph, "haybale-testing:node:PerformanceProbeNode")
    # Fires the dynamic-port rejig that adds the widget-bearing inlets.
    wrapper.node.ports["port_count"].set_value(3)
    graph.force_validation()
    wrapper.node.props.skin = SKINS[request.param].class_identity.registry_key
    drawn = await cards.draw(wrapper)
    assert drawn.with_class("hw-detail-widget"), "the probe draws no widget: it cannot tell the ranks apart"
    return drawn


def _at(card: Card, detail: NodeDetail, *, collapsed: bool = False) -> Card:
    """``card`` redrawn at ``detail``, folded or not."""
    card.wrapper.node.props.detail = detail.value
    card.wrapper.node.props.collapsed = collapsed
    card.redraw()
    assert "error-node-card" not in card.frame().classes, f"the skin failed at {detail}, {collapsed=}"
    return card


def _count(card: Card, detail: NodeDetail, *, collapsed: bool = False) -> int:
    return len(_at(card, detail, collapsed=collapsed).elements())


# =============================================================================
# Detail hides, collapse builds
# =============================================================================


async def test_every_unfolded_rank_builds_the_same_elements(card):
    counts = {detail: _count(card, detail) for detail in NodeDetail}

    assert len(set(counts.values())) == 1, f"a rank gates construction instead of tagging: {counts}"


async def test_a_folded_card_builds_fewer_elements_than_any_rank(card):
    """An unlinked node folds to its title and badges, with no pins at all."""
    unfolded = min(_count(card, detail) for detail in NodeDetail)

    assert _count(card, NodeDetail.FULL, collapsed=True) < unfolded


async def test_folding_ignores_the_rank(card):
    """``collapsed`` decides alone: the rank underneath cannot leak back into the card."""
    folded = {detail: _count(card, detail, collapsed=True) for detail in NodeDetail}

    assert len(set(folded.values())) == 1, folded


def _inlets(card: Card) -> list[Any]:
    """The generated FLOAT inlets ("Input 0" ...): each draws a label and a widget."""
    inlets = [p for p in card.wrapper.node.get_visible_ports() if p.label.startswith("Input ")]
    assert len(inlets) == 3
    return inlets


async def test_each_inlets_widget_carries_its_class_at_every_rank(card):
    for detail in NodeDetail:
        _at(card, detail)
        for port in _inlets(card):
            widget = card.widget(port.id)
            assert widget is not None, f"{port.id} has no widget at {detail}: it must always be built"
            assert "hw-detail-widget" in widget.ui_element.classes, (port.id, detail)


async def test_each_inlets_label_carries_its_class_at_every_rank(card):
    for detail in NodeDetail:
        _at(card, detail)
        for port in _inlets(card):
            labels = [el for el in card.elements() if isinstance(el, ui.label) and el.text == port.label]
            assert labels, f"{port.id} has no label at {detail}: it must always be built"
            assert all("hw-detail-label" in el.classes for el in labels), (port.id, detail)


async def test_a_folded_card_builds_no_widget_and_no_label(card):
    """Folding is a construction gate: nothing to tag, because nothing is built."""
    _at(card, NodeDetail.FULL, collapsed=True)

    assert not card.with_class("hw-detail-widget")
    assert not card.with_class("hw-detail-label")


@pytest.mark.parametrize("collapsed", [False, True])
async def test_the_card_carries_the_canvas_classes(card, collapsed):
    """The folded branch writes its own class list, so it needs its own check."""
    frame = _at(card, NodeDetail.FULL, collapsed=collapsed).frame()

    assert "zoom-pan-lod0" in frame.classes


# =============================================================================
# The comment badge
# =============================================================================


def _badges(card: Card, comment: str) -> int:
    """How many tooltips on the card read ``comment``."""
    return sum(1 for el in card.elements() if isinstance(el, ui.tooltip) and el.text == comment)


def _comment(card: Card, comment: str, *, collapsed: bool = False) -> Card:
    card.wrapper.node.props.comment = comment
    return _at(card, NodeDetail.FULL, collapsed=collapsed)


async def test_a_comment_draws_a_badge(card):
    assert _badges(_comment(card, "why this node exists"), "why this node exists") == 1


async def test_no_comment_draws_no_badge(card):
    _comment(card, "")

    assert not [
        el
        for el in card.elements()
        if isinstance(el, ui.button) and el.props.get("icon") == hui.icon.message
    ]


async def test_whitespace_alone_is_no_comment(card):
    assert _badges(_comment(card, "   \n  "), "   \n  ") == 0


async def test_the_badge_survives_folding(card):
    assert _badges(_comment(card, "load bearing", collapsed=True), "load bearing") == 1


async def test_the_badge_is_drawn_at_every_rank(card):
    card.wrapper.node.props.comment = "still here"
    for detail in NodeDetail:
        assert _badges(_at(card, detail), "still here") == 1, detail


# =============================================================================
# The retired flags
# =============================================================================


@pytest.mark.parametrize("gone", ["condensed", "show_comment"])
def test_node_properties_no_longer_declare(gone):
    """Each was declared and never read, which is how it survived: nothing failed when it did nothing."""
    assert gone not in settings_fields(NodeProperties)
    assert gone not in NodeProperties.REDRAW_FIELDS


def test_the_comment_itself_survives():
    """The text stays, and a change to it redraws the card: only its visibility flag went."""
    assert "comment" in settings_fields(NodeProperties)
    assert "comment" in NodeProperties.REDRAW_FIELDS
