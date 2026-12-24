"""A fold's header on a stacked card is its FoldWidget, drawn through the skin's widget funnel.

The skin canon: a skin writes nothing; its controls are widgets drawn with ``render_widget``,
whose writes check the level mode, and an operable widget requires ``operate`` (ADR 0060).
``FoldWidget``'s docstring: a click on the header opens or closes the fold. So the header is
the fold's widget, stamped ``operate``, and the click that toggles the fold is the widget's:
the skin's row around it writes nothing.

``FoldProbeNode`` has three folds: ``solver`` (configs), ``inputs`` (inlets) and ``advanced``,
closed. Its default card is drawn as the canvas draws it (``on_card.py``); a click comes from
the browser (``on_page.click``).
"""

from __future__ import annotations

from typing import Any

import pytest
from nicegui import ui

from haybale_testing.nodes.testbed.fold_probe import FoldProbeNode
from haywire.barn.builtin.widgets.fold_widget import FoldWidget
from haywire.core.access import LevelMode
from haywire.ui.access_stamp import stamped_mode
from tests.conftest import make_node
from tests.ui.widget.on_page import click

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

FOLDS = {"solver", "inputs", "advanced"}


@pytest.fixture
async def card(cards: Any, graph: Any) -> Any:
    return await cards.draw(make_node(graph, FoldProbeNode.class_identity.registry_key))


def _headers(card: Any) -> dict[str, ui.element]:
    return {str(el.props["data-hw-fold-id"]): el for el in card.with_prop("data-hw-fold-id")}


async def test_each_header_is_its_folds_widget(card):
    headers = _headers(card)

    assert headers.keys() == FOLDS
    for fold_id, header in headers.items():
        widget = card.widget(fold_id)
        assert isinstance(widget, FoldWidget), fold_id
        assert widget.ui_element is header


async def test_each_header_requires_operate(card):
    """A fold opens in operate mode, as any operable widget does."""
    headers = _headers(card)

    assert headers.keys() == FOLDS
    for header in headers.values():
        assert stamped_mode(header) is LevelMode.OPERATE


async def test_a_click_on_the_header_opens_a_closed_fold(card, user):
    fold = card.wrapper.node.ports["advanced"]
    assert fold.get_value() is False

    click(user, _headers(card)["advanced"])

    assert fold.get_value() is True


async def test_a_click_on_the_row_around_the_header_writes_nothing(card, user):
    """Only the widget root listens for clicks: the skin's row writes nothing."""
    fold = card.wrapper.node.ports["advanced"]
    header = _headers(card)["advanced"]
    assert header.parent_slot is not None
    row = header.parent_slot.parent

    click(user, row)

    assert fold.get_value() is False
