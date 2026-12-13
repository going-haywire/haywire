"""The volume browser in a real browser: the dialog is dragged by its title."""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, expect

from tests.ui.harness.nav import goto_ready

pytestmark = pytest.mark.ui


def test_the_dialog_is_dragged_by_its_title(page: Page, harness) -> None:
    goto_ready(page, f"{harness}/volume-browser")
    card = page.locator(".q-dialog .q-card")
    title = page.get_by_text("Drag me", exact=True)
    # hover() waits until the title holds still: the dialog opens with a scale animation.
    title.hover()
    box = title.bounding_box()
    assert box is not None
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2

    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x - 120, y + 60, steps=4)
    page.mouse.up()

    expect(card).to_have_attribute("style", re.compile(r"translate\(-120px, 60px\)"))
