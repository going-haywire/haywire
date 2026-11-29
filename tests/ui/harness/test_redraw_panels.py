"""A node's redraw rebuilds the Properties editor showing it, in a real browser.

Drives the ``/redraw-panels`` harness route: a real GraphEditor level and a real
Properties editor on one session, with a Settings Probe selected. A library's state
change is a new menu choice plus ``redraw()`` from another thread. A browser shows
what a unit test cannot: the rebuilt menu's choices, the focus of the field being
typed in, and the scroll position of the rebuilt content.
"""

from __future__ import annotations

import pytest
from playwright.sync_api import Page, expect

from tests.ui.harness.nav import goto_ready

pytestmark = pytest.mark.ui

_PROPERTIES = '[data-testid="properties"]'
_CONTENT = f'{_PROPERTIES} [data-hw-mode-scope="session"]'
_SOURCE_ROW = f'{_PROPERTIES} [data-field="example_source"]'


def _open(page: Page, harness, surface: str) -> None:
    goto_ready(page, f"{harness}/redraw-panels?surface={surface}")
    expect(page.locator(_PROPERTIES)).to_be_visible()


def _redraw_and_wait_for_rebuild(page: Page) -> None:
    """Change the menu's state and redraw from a thread; return once the row was rebuilt."""
    row = page.locator(_SOURCE_ROW).element_handle()
    page.get_by_test_id("redraw-found").click()
    expect(page.get_by_test_id("redraw-count")).to_have_text("1")
    page.wait_for_function("(el) => !el.isConnected", arg=row)


def test_a_redraw_from_a_thread_shows_new_choices_in_node_settings(page: Page, harness):
    _open(page, harness, "settings")

    _redraw_and_wait_for_rebuild(page)
    page.locator(f"{_SOURCE_ROW} .q-select").click()

    expect(page.locator(".q-menu .q-item", has_text="found-1")).to_be_visible()


def test_a_redraw_from_a_thread_shows_new_choices_in_a_promoted_setting_on_the_card(page: Page, harness):
    goto_ready(page, f"{harness}/redraw-panels?surface=settings&promote=true")
    node_id = page.get_by_test_id("node-id").get_attribute("data-node")
    card = page.locator(f'.graph-canvas [data-node-id="{node_id}"]')
    menu = card.locator(".q-select")
    expect(menu).to_have_count(1)
    built = menu.element_handle()

    page.get_by_test_id("redraw-found").click()
    expect(page.get_by_test_id("redraw-count")).to_have_text("1")
    page.wait_for_function("(el) => !el.isConnected", arg=built)
    menu.click()

    expect(page.locator(".q-menu .q-item", has_text="found-1")).to_be_visible()


def test_a_rebuild_keeps_the_scroll_position(page: Page, harness):
    _open(page, harness, "settings")
    content = page.locator(_CONTENT)
    top = content.evaluate("(el) => { el.scrollTop = 240; return el.scrollTop; }")
    assert top > 100, "the Node Settings content must scroll for this test"

    _redraw_and_wait_for_rebuild(page)

    assert content.evaluate("(el) => el.scrollTop") == top


def test_typing_a_label_keeps_the_field_and_its_focus(page: Page, harness):
    """Each keystroke writes the label and redraws the card; the panel being typed in stays."""
    _open(page, harness, "node")
    field = page.locator(f'{_PROPERTIES} [data-field="label"] input')
    field.click()
    handle = field.element_handle()

    field.press("Control+a")
    field.press_sequentially("Mixer", delay=120)
    expect(page.locator(".graph-canvas", has_text="Mixer")).to_be_visible()
    # A dispatched click: a real one would move the focus to the button.
    page.get_by_test_id("ping").dispatch_event("click")
    expect(page.get_by_test_id("pong")).to_have_text("1")

    assert handle.evaluate("(el) => el.isConnected && document.activeElement === el")
    expect(field).to_have_value("Mixer")
