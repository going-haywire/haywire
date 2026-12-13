"""The volume browser in a real browser: dragged by its title bar, its columns level."""

from __future__ import annotations

import pytest
from playwright.sync_api import Page, expect

from tests.ui.harness.nav import goto_ready

pytestmark = pytest.mark.ui


def test_the_browser_is_dragged_by_its_title_bar(page: Page, harness) -> None:
    # Tall enough that the drag does not reach the window's edge, where the popup stops.
    page.set_viewport_size({"width": 1280, "height": 1000})
    goto_ready(page, f"{harness}/volume-browser")
    card = page.locator(".hw-popup-card")
    bar = page.locator(".hw-popup-title-bar")
    # hover() waits until the bar holds still after the popup opens.
    bar.hover()
    before, grab = card.bounding_box(), bar.bounding_box()
    assert before is not None
    assert grab is not None
    # Beside the title's text: the whole bar is the handle.
    x, y = grab["x"] + grab["width"] * 0.6, grab["y"] + grab["height"] / 2

    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x - 120, y + 60, steps=4)
    page.mouse.up()

    after = card.bounding_box()
    assert after is not None
    assert (round(after["x"] - before["x"]), round(after["y"] - before["y"])) == (-120, 60)


def test_the_volume_list_starts_level_with_the_filter(page: Page, harness) -> None:
    goto_ready(page, f"{harness}/volume-browser")
    # The first row of the list (the built-in volumes come before Scans).
    volume = page.locator(".hw-popup-card .hw-list-item-label").first.locator("xpath=../..")
    field = page.locator(".hw-popup-card .q-field").first
    # hover() waits until the popup holds still after it opens.
    volume.hover()

    volume_box, field_box = volume.bounding_box(), field.bounding_box()

    assert volume_box is not None
    assert field_box is not None
    assert abs(volume_box["y"] - field_box["y"]) < 1


@pytest.mark.parametrize(
    "way", ["a click beside it", "a click beside it after a drag and a redraw", "Escape"]
)
@pytest.mark.parametrize("via", ["page", "menu"])
def test_the_browser_closes(page: Page, harness, way: str, via: str) -> None:
    """Opened from a menu row as Load Graph is, which goes away with its menu, too."""
    goto_ready(page, f"{harness}/volume-browser?via={via}")
    if via == "menu":
        page.get_by_role("button", name="Graphs").click()
        page.get_by_text("Load Graph", exact=True).click()
    card = page.locator(".hw-popup-card")
    card.hover()

    if way.endswith("after a drag and a redraw"):
        bar = page.locator(".hw-popup-title-bar").bounding_box()
        assert bar is not None
        x, y = bar["x"] + bar["width"] * 0.6, bar["y"] + bar["height"] / 2
        page.mouse.move(x, y)
        page.mouse.down()
        page.mouse.move(x - 40, y + 20, steps=4)
        page.mouse.up()
        # A search redraws the popup from the server, which once made the dragged popup
        # a placed one: a clear backdrop that a click went through.
        page.locator(".hw-popup-card input").first.fill("zzz")
        expect(page.get_by_text("zzz", exact=False).last).to_be_visible()
    if way == "Escape":
        page.keyboard.press("Escape")
    else:
        page.mouse.click(5, 5)

    expect(card).to_have_count(0)
