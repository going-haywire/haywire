"""Widget nodes on a stage in level mode operate, driven through a real browser.

The ``/graph-widget-nodes`` route puts a Float Slider and a Menu on a stage canvas
and wires the slider into a Float Number off stage. Polled echoes show what the
number's inlet and the menu's outlet hold, so these assert what reached the model.
"""

from __future__ import annotations

import pytest
from playwright.sync_api import Page, expect

from tests.ui.harness.nav import goto_ready, wait_for_canvas_settled

_PATH = "/graph-widget-nodes"

pytestmark = pytest.mark.ui


def _open(page: Page, harness, mode: str = "operate") -> None:
    goto_ready(page, f"{harness}{_PATH}?mode={mode}")
    page.wait_for_selector(".ui-node-slot")
    wait_for_canvas_settled(page)
    # Fit-to-content zooms out as the stage fills; measure at zoom 1, the top-left in view.
    page.evaluate(
        """() => {
            const c = document.querySelector('.zoom-pan-container')._zoomPanControls;
            c.setZoom(1); c.setPan(0, 0);
        }"""
    )
    wait_for_canvas_settled(page)


def _card(page: Page, name: str):
    node_id = page.locator(f'[data-testid="{name}-node-id"]').get_attribute("data-node")
    return page.locator(f'[id="{node_id}"]')


def test_a_menu_pick_on_stage_sends_the_item(page: Page, harness):
    _open(page, harness)
    _card(page, "menu").locator(".q-select").first.click()
    page.get_by_role("option", name="Two").click()
    expect(page.locator('[data-testid="echo-menu"]')).to_have_text("Two")


def _box(locator) -> dict:
    box = locator.bounding_box()
    assert box is not None
    return box
