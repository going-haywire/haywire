"""A Quasar menu opened inside a ``Popup`` paints over the popup's card.

Drives the ``/popup-select`` harness route: a centred ``Popup`` on the app's stylesheet, with a
select at the top of its card. The expected order comes from the design guide, §2.9: a
``Popup`` sits below Quasar's interaction tier, where ``QMenu`` is, so a select's options or a
context menu opened inside a popup clears the card with no lift (#674).
"""

from __future__ import annotations

import pytest
from playwright.sync_api import Page, expect

from tests.ui.harness.nav import goto_ready

pytestmark = pytest.mark.ui


def test_a_selects_options_open_over_the_popups_card(page: Page, harness) -> None:
    goto_ready(page, f"{harness}/popup-select")
    page.click("#open-popup")
    card = page.locator(".hw-popup-card")
    expect(card).to_be_visible()

    page.locator(".popup-select").click()
    option = page.locator(".q-menu .q-item").last
    expect(option).to_be_visible()

    box, frame = option.bounding_box(), card.bounding_box()
    assert box is not None
    assert frame is not None
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    # Only a point the card covers too can show which of the two is on top.
    assert frame["x"] < x < frame["x"] + frame["width"], "the option lies beside the card"
    assert frame["y"] < y < frame["y"] + frame["height"], "the option lies below the card"
    on_top = page.evaluate(
        "([x, y]) => !!document.elementFromPoint(x, y)?.closest('.q-menu')",
        [x, y],
    )
    assert on_top, "the popup's card covers the select's options"
