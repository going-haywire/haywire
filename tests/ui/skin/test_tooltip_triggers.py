"""Tooltip triggers on a card must be small, and must never nest.

A tooltip trigger is an element carrying ``data-hw-tip``; the page's hover-tip
script shows the tip while the pointer is over the innermost one. A trigger that
is a container (a port's content column, a config row) shows its tip wherever
the pointer crosses the card body, and nested triggers swap tips on every small
movement, so each trigger is one thing the user points at.

The tips cost the server nothing on hover: a card registers no hover listener.
The old server-side tooltips made a round trip on every crossing and froze the
start of a pan for ~0.5s in Firefox on a 300-node graph.

These tests pin the SHAPE:

  * no trigger contains another trigger
  * no trigger is a layout container
  * triggers still exist (a card that lost its tooltips passes every
    "is it fast" check ever written)
  * a trigger carries its port's text, and no card element listens for hovers
  * every pin is a trigger, of its port's label

A card is drawn on a page as the canvas draws it, through the studio's ``SkinFactory`` and a real
``UINode`` (``on_card.py``), with the default skin.
"""

from __future__ import annotations

import pytest
from nicegui import ui

from haywire.ui.hover_tip import TIP_ATTR
from tests.ui.skin.on_card import PIN, Card, is_inside

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

#: Classes that mark a LAYOUT container — something that wraps a label and a
#: widget. A tooltip trigger must never be one of these.
_CONTAINER_CLASSES = ("compact-fields", "node-card", "nicegui-row", "nicegui-column")


def _node(graph):
    """A node with widget-bearing inlets AND a config port, so both tooltip
    call sites in the studio skin are exercised by one render.
    """
    from haybale_testing.nodes.testbed.performance_probe import PerformanceProbeNode

    wrapper = graph.create_node_wrapper(PerformanceProbeNode.class_identity.registry_key, position=(0, 0))
    assert wrapper is not None
    wrapper.node.ports["port_count"].set_value(3)
    graph.force_validation()
    return wrapper


def _fold_node(graph):
    """A node whose ports sit in folds, so the fold header's tooltip — hosted
    on the header row, triggered by its triangle — is exercised too.
    """
    from haybale_testing.nodes.testbed.fold_probe import FoldProbeNode

    wrapper = graph.create_node_wrapper(FoldProbeNode.class_identity.registry_key, position=(0, 0))
    assert wrapper is not None
    return wrapper


def _label_node(graph):
    """A node whose config port shows its value with ``LabelWidget``, which adds its
    text to the port's tip rather than drawing a tip of its own.
    """
    from haybale_testing.nodes.testbed.chip_field_probes import LongLabelProbeNode

    wrapper = graph.create_node_wrapper(LongLabelProbeNode.class_identity.registry_key, position=(0, 0))
    assert wrapper is not None
    return wrapper


@pytest.fixture(params=[_node, _fold_node, _label_node], ids=["widgets_and_configs", "folds", "label"])
async def rendered(request, cards, graph) -> Card:
    return await cards.draw(request.param(graph))


def _triggers(card: Card) -> list[ui.element]:
    """Every tooltip trigger: every element carrying the tip's text."""
    return card.with_prop(TIP_ATTR)


async def test_a_card_still_has_tooltip_triggers(rendered) -> None:
    """Guard the guards: deleting every tooltip would satisfy the two tests
    below trivially, and would look like a performance win.
    """
    assert _triggers(rendered), "the card carries no tooltip triggers at all"


async def test_every_pin_is_a_trigger_of_its_ports_label(rendered) -> None:
    """``add_pin_tooltip``: a pin shows its port's label while the pointer is over it."""
    ports = rendered.wrapper.node.ports
    assert rendered.pins()
    assert all(pin.props.get(TIP_ATTR) == ports[pin.props[PIN]].label for pin in rendered.pins())


async def test_no_tooltip_trigger_contains_another(rendered) -> None:
    triggers = _triggers(rendered)
    nested = [
        (outer, inner)
        for outer in triggers
        for inner in triggers
        if outer is not inner and is_inside(outer, inner)
    ]
    assert not nested, (
        "a tooltip trigger contains another, so one pointer movement fires "
        "several hover round trips: "
        + ", ".join(f"{sorted(outer.classes)} contains {sorted(inner.classes)}" for outer, inner in nested)
    )


async def test_no_tooltip_trigger_is_a_layout_container(rendered) -> None:
    offenders = [el for el in _triggers(rendered) if any(cls in el.classes for cls in _CONTAINER_CLASSES)]
    assert not offenders, (
        "a tooltip trigger is a layout container spanning a label and a widget, "
        "so it fires wherever the pointer crosses the card body: "
        + ", ".join(sorted(str(sorted(el.classes)) for el in offenders))
    )


async def test_a_trigger_carries_its_text_and_nothing_listens_for_hovers(rendered) -> None:
    triggers = _triggers(rendered)
    assert all(str(el.props[TIP_ATTR]).strip() for el in triggers), "a trigger carries an empty tip"
    hover_listeners = [
        el
        for el in rendered.elements()
        # NiceGUI has no public view of an element's listeners: they are what the browser is sent.
        if any(listener.type in ("mouseenter", "mouseleave") for listener in el._event_listeners.values())
    ]
    assert not hover_listeners, (
        "a card element listens for hovers on the server, so each crossing costs a round trip: "
        + ", ".join(sorted(str(sorted(el.classes)) for el in hover_listeners))
    )
