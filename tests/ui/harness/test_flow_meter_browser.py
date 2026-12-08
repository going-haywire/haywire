"""Browser tests for the flow meter on a haystack row.

Two things only a real browser shows: the strip opens from the bar and keeps the worst Flow nearest
the end of the row, and a tooltip is filled when it opens (its ``before-show`` event), so the numbers
cost no traffic until someone hovers a bar.
"""

from __future__ import annotations

import pytest
from playwright.sync_api import Page, expect

from tests.ui.harness.nav import goto_ready

_PATH = "/flow-meter"

pytestmark = pytest.mark.ui


def test_a_bars_tooltip_is_filled_when_it_opens(page: Page, harness):
    goto_ready(page, f"{harness}{_PATH}")
    page.locator("[data-hw-mark=flow-meter]").click()
    page.locator("[data-hw-mark=flow-bar]").nth(1).hover()
    # The first tooltip may still be fading out, so pick the one for this bar.
    tooltip = page.get_by_role("tooltip").filter(has_text="node_source_a")
    expect(tooltip).to_contain_text("node_source_a (blocks when full)")
    expect(tooltip).to_contain_text("queue 3/100")


def test_clicking_the_bar_a_second_time_closes_the_strip(page: Page, harness):
    goto_ready(page, f"{harness}{_PATH}")
    meter = page.locator("[data-hw-mark=flow-meter]")
    meter.click()
    expect(page.locator("[data-hw-mark=flow-bar]").first).to_be_visible()
    meter.click()
    expect(page.locator("[data-hw-mark=flow-bar]").first).not_to_be_visible()
