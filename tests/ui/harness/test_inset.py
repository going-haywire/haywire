"""An Inset in a real browser: its widgets operate, everything else is the host card's.

The ``/graph-inset`` route draws a Group card with the Inset skin; its interior
puts a Float Slider on stage. Polled echoes show the slider's value and whether
the host history can undo.
"""

from __future__ import annotations

import pytest
from playwright.sync_api import FloatRect, Page, expect

from tests.ui.harness.nav import goto_ready, wait_for_canvas_settled
from tests.ui.harness.probe import attr

_PATH = "/graph-inset"

pytestmark = pytest.mark.ui


def _open(page: Page, harness, mode: str) -> str:
    """Open the page in ``mode``; return the Inset card's id."""
    goto_ready(page, f"{harness}{_PATH}?mode={mode}")
    page.wait_for_selector("[data-hw-inset] .q-slider")
    wait_for_canvas_settled(page)
    return attr(page, '[data-testid="inset-card-id"]', "data-node")


def _body_box(page: Page) -> FloatRect:
    body = page.locator("[data-hw-inset]").first
    body.scroll_into_view_if_needed()
    found = body.bounding_box()
    assert found is not None
    return found


def _expect_selected(page: Page, node_id: str) -> None:
    """The canvas's server-side selection is exactly ``node_id``."""
    expect(page.locator('[data-testid="echo-selection"]')).to_have_text(node_id)


def test_a_press_on_the_body_selects_the_host_card(page: Page, harness):
    card_id = _open(page, harness, "edit")
    body = _body_box(page)

    # Low in the body, clear of the slider widget and of the card's resize grip.
    page.mouse.click(body["x"] + body["width"] / 2, body["y"] + body["height"] - 25)

    _expect_selected(page, card_id)


def _body_point(page: Page) -> tuple[float, float]:
    """A point low in the body, clear of the slider widget and of the card's resize grip."""
    body = _body_box(page)
    return body["x"] + body["width"] / 2, body["y"] + body["height"] - 25


def _position(page: Page) -> str:
    return page.locator('[data-testid="echo-position"]').inner_text()


def _drag_body(page: Page) -> None:
    x, y = _body_point(page)
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 80, y + 40, steps=8)
    page.mouse.up()


def test_dragging_the_body_moves_the_host_card(page: Page, harness):
    _open(page, harness, "edit")
    before = _position(page)

    _drag_body(page)

    expect(page.locator('[data-testid="echo-position"]')).not_to_have_text(before)


def test_double_click_on_the_body_enters(page: Page, harness):
    card_id = _open(page, harness, "operate")
    x, y = _body_point(page)

    page.mouse.dblclick(x, y)

    expect(page.locator('[data-testid="enter-log"]')).to_have_text(card_id)
