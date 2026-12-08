"""Browser regression for the Models editor's filter section: a real menu, real dropdowns."""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, expect

from tests.ui.harness.nav import goto_ready

pytestmark = pytest.mark.ui


def _toggle_section(page: Page) -> None:
    page.locator(".q-btn", has_text="filter_alt").click()


def _add(page: Page, label: str) -> None:
    page.locator(".q-btn", has_text=re.compile("^add$")).click()
    page.locator(".q-menu").get_by_text(label, exact=True).click()


def test_plus_adds_a_field_and_its_dropdown_stays_open_between_picks(page: Page, harness: str) -> None:
    goto_ready(page, f"{harness}/models-filters")
    aaa, bbb = page.get_by_text("Aaa", exact=True), page.get_by_text("Bbb", exact=True)
    expect(aaa).to_be_visible()
    expect(page.locator(".q-select")).to_have_count(0)

    _toggle_section(page)
    expect(page.locator(".q-select")).to_have_count(0)
    _add(page, "Tags")
    page.locator(".q-select").click()
    page.locator(".q-menu .q-item", has_text="anime").click()
    expect(bbb).to_have_count(0)
    # A rebuilt select would have closed this dropdown after the first pick.
    page.locator(".q-menu .q-item", has_text="photo").click()
    expect(bbb).to_be_visible()
    expect(page.locator(".q-select .q-chip")).to_have_count(2)
