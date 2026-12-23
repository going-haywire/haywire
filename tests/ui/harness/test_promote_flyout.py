"""The settings-row "Promote to" flyout, in a real browser.

This CANNOT be covered in-process. A nested ``ui.menu`` that never opens, and an
anchor that greys itself, both render identically in the NiceGUI element tree —
``poll``/structure assertions pass straight through the breakage. Only a browser
shows it. See ``.insights/project_submenu_leaf_counting_traps.md``.

Two failure modes this pins down:

* **the greyed anchor** — a fully populated flyout that cannot be opened, with
  nothing in the DOM saying why beyond ``opacity: 0.4``;
* **the flyout that never opens** — hover does nothing, and the directions are
  unreachable.

Promotion entries are structural: they render only for a bag with an owning
node, which is why this uses ``/node-attached`` rather than ``/node``.
"""

from __future__ import annotations

import pytest
from playwright.sync_api import Page

from .nav import goto_ready

_PATH = "/node-attached?class=haybale_testing.nodes.testbed.settings_probe.SettingsProbeNode&bag=example"


#: The row menu's flyout anchor, told by the sideways arrow every flyout anchor carries
#: (``hui.flyout_category``); the row menu's one flyout is Promote. The text is matched on the
#: icon's child: Quasar puts an icon's ligature in a span, so ``.q-icon:text-is()`` matches nothing.
_ANCHOR = '[data-row-menu] .q-item:has(.q-icon > span:text-is("keyboard_arrow_right"))'
#: The row menu's own entries; a flyout's leaves are teleported out of it.
_ENTRIES = "[data-row-menu] .q-item"
#: The promotion directions: PortType names, the facts a leaf carries.
_DIRECTIONS = ("inlet", "outlet", "config")


def _open_row_menu(page: Page, harness, field: str):
    goto_ready(page, f"{harness}{_PATH}")
    row = page.locator(f'[data-field="{field}"]')
    row.locator(".sf-label").first.click(button="right")
    page.wait_for_selector(".q-menu")
    return row


def test_the_promote_anchor_is_not_greyed(page: Page, harness):
    """Regression: a submenu anchor whose body draws no counted leaf greys
    ITSELF retroactively — a menu you can see and cannot open.
    """
    _open_row_menu(page, harness, "optional_int")
    anchor = page.locator(_ANCHOR).first

    assert anchor.is_visible()
    assert anchor.evaluate("e => getComputedStyle(e).opacity") == "1"
    assert "hw-disabled" not in (anchor.get_attribute("class") or "")


def test_hovering_the_anchor_opens_every_eligible_direction(page: Page, harness):
    _open_row_menu(page, harness, "optional_int")
    page.locator(_ANCHOR).first.hover()

    for direction in _DIRECTIONS:
        leaf = page.locator(f'.q-menu .q-item:has-text("{direction}")').last
        leaf.wait_for(state="visible", timeout=10_000)


def test_promotion_nests_rather_than_flattening(page: Page, harness):
    """The top level carries ONE promotion entry, not one per direction."""
    _open_row_menu(page, harness, "optional_int")
    assert page.locator(_ANCHOR).count() == 1, "one promotion entry"
    entries = [t.strip().splitlines()[0] for t in page.locator(_ENTRIES).all_inner_texts()]
    assert not [t for t in entries if t in _DIRECTIONS], f"directions must live inside the flyout: {entries}"


def test_an_absent_default_field_still_offers_set_to_none(page: Page, harness):
    """The reported trap, at the surface where it bit.

    "Set to none" was once hidden when the declared default was already absence,
    on the reasoning that Reset lands there anyway — but Reset greys while the
    field carries no local opinion, so that left no enabled route back at all.
    """
    _open_row_menu(page, harness, "optional_int")
    wrapper_entries = page.locator(_ENTRIES).count()
    page.keyboard.press("Escape")
    _open_row_menu(page, harness, "example_int")
    # A wrapper field lists one entry more than a plain one: Set to none, beside Reset.
    assert wrapper_entries == page.locator(_ENTRIES).count() + 1


@pytest.mark.parametrize("field", ["optional_int", "example_int"])
def test_reset_is_listed_for_every_row(page: Page, harness, field: str):
    """Listed permanently and greyed while clean — so the menu never renders
    empty and its shape does not shift with the current value.
    """
    _open_row_menu(page, harness, field)
    # Reset is the entry beside the Promote anchor: listed whatever the value.
    assert page.locator(_ENTRIES).count() > page.locator(_ANCHOR).count()
