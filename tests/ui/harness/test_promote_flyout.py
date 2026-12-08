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

from playwright.sync_api import Page

from .nav import goto_ready

_PATH = "/node-attached?class=haybale_testing.nodes.testbed.settings_probe.SettingsProbeNode&bag=example"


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
    anchor = page.locator('.q-menu .q-item:has-text("Promote to")').first

    assert anchor.is_visible()
    assert anchor.evaluate("e => getComputedStyle(e).opacity") == "1"
    assert "hw-disabled" not in (anchor.get_attribute("class") or "")


def test_an_absent_default_field_still_offers_set_to_none(page: Page, harness):
    """The reported trap, at the surface where it bit.

    "Set to none" was once hidden when the declared default was already absence,
    on the reasoning that Reset lands there anyway — but Reset greys while the
    field carries no local opinion, so that left no enabled route back at all.
    """
    _open_row_menu(page, harness, "optional_int")
    texts = [t.strip() for t in page.locator(".q-menu .q-item").all_inner_texts()]
    assert "Set to none" in texts
