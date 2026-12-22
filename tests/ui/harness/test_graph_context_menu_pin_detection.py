"""Pin detection is structural (canvas.vue's ``handleContextMenu``), not skin-owned.

``render_pin`` emits ``data-pin-id`` on every pin from every skin, so the
canvas's context-menu router treats any element carrying it (and no
``data-hw-menu-surface-id`` ancestor) as a pin — regardless of which skin
drew it — and opens ``PinMenu``. This is checked BEFORE the node branch,
since a pin sits inside a node's DOM and would otherwise be swallowed by it
(canvas.vue, "Structural: a pin"). Uses ``/graph-connect``'s fixture (real
nodes with real pins, full GraphCanvasManager wiring) since it already
exposes ``.connection-pin`` elements — see ``test_graph_connect.py``.
"""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from haywire.api.workbench import hui
from haywire.ui.elements.elements import MENU_ROW_ICON_CLASS
from tests.ui.harness.nav import goto_ready, wait_for_canvas_settled

_PATH = "/graph-connect"

pytestmark = pytest.mark.ui


def _pin_center(page: Page, id_fragment: str) -> dict:
    return page.evaluate(
        """(frag) => {
            const pin = [...document.querySelectorAll('.connection-pin')]
                .find(e => e.id.includes(frag));
            if (!pin) throw new Error('pin not found: ' + frag);
            const r = pin.getBoundingClientRect();
            return { x: r.left + r.width/2, y: r.top + r.height/2 };
        }""",
        id_fragment,
    )


def _node_body_center(page: Page, id_fragment: str) -> dict:
    """Screen-space center of a node's own card body (not a pin) — the safe
    right-click target for asserting the pin branch does not swallow nodes.
    """
    return page.evaluate(
        """(frag) => {
            const node = [...document.querySelectorAll('[data-node-id]')]
                .find(e => e.id.includes(frag) || e.getAttribute('data-node-id').includes(frag));
            if (!node) throw new Error('node not found: ' + frag);
            const card = node.querySelector('.node-card') || node;
            const r = card.getBoundingClientRect();
            return { x: r.left + r.width * 0.5, y: r.top + r.height * 0.5 };
        }""",
        id_fragment,
    )


def _open(page: Page, harness) -> None:
    goto_ready(page, f"{harness}{_PATH}")
    page.wait_for_selector("[data-node-id]")
    page.wait_for_selector(".connection-pin")
    wait_for_canvas_settled(page)


def _menu_icon(page: Page, name: str):
    """A menu row by its ``hui.icon`` constant: the rows' labels are free to change (CS-V6)."""
    # By the icon's whole text, not ``:text-is()``: Quasar puts an icon's ligature in a child span.
    return page.locator(f".{MENU_ROW_ICON_CLASS}").filter(has_text=re.compile(f"^{re.escape(name)}$"))


def _wait_for_icon(page: Page, name: str) -> None:
    """Wait until a menu row with icon *name* is on the page, or five seconds; the caller asserts.

    A menu opens after a round trip to the server, so how long it takes varies.
    """
    try:
        _menu_icon(page, name).first.wait_for(state="attached", timeout=5000)
    except PlaywrightTimeoutError:
        pass


def test_right_click_on_a_pin_opens_the_pin_menu(page: Page, harness):
    """A right-click on an element carrying data-pin-id (and no
    data-hw-menu-surface-id) opens PinMenu — proven by ``PinEditMenuPanel``'s
    "Edit Source" row, which is only ever drawn on that surface.
    """
    _open(page, harness)
    pos = _pin_center(page, "exec@BeginPlayProbe")

    page.mouse.click(pos["x"], pos["y"], button="right")
    _wait_for_icon(page, hui.icon.node_source)

    # The "Edit Source" submenu anchor is drawn directly into the popup, so it is
    # present as soon as PinMenu opens — no hover navigation needed. Its body
    # (Type / Widget) is built eagerly inside a closed flyout, so assert on
    # the anchor rather than on what it contains.
    assert _menu_icon(page, hui.icon.node_source).count() > 0, (
        "right-clicking a pin should open PinMenu (the Edit Source submenu row)"
    )
    # The selection menu's distinguishing content must NOT be present —
    # proves the pin branch, not the node/selection branch, was taken.
    assert _menu_icon(page, hui.icon.copy).count() == 0


def test_right_click_on_a_node_body_still_opens_the_selection_menu(page: Page, harness):
    """A right-click on the node body (not a pin) still opens the selection
    menu — the pin branch (checked first, since a pin sits inside a node)
    must not swallow the node case.
    """
    _open(page, harness)
    pos = _node_body_center(page, "BeginPlayProbe")

    page.mouse.click(pos["x"], pos["y"], button="right")
    _wait_for_icon(page, hui.icon.copy)

    assert _menu_icon(page, hui.icon.copy).count() > 0, (
        "right-clicking a node body should open the selection menu (Copy Selection panel)"
    )
