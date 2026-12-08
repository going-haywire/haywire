"""A styled edge's Style flyout: a picker opened in it works and keeps the menu open."""

from __future__ import annotations

import pytest
from playwright.sync_api import Page

from tests.ui.harness.nav import goto_ready, wait_for_canvas_settled

_PATH = "/graph-edge-appearance"
_STYLED = 'path.hw-edge[data-edge-id*="[note_out]->"]'
#: The context-menu popup, not the selection toolbar that a right-click selection also shows.
_POPUP = ".hw-popup-card:not(:has(.hw-selection-toolbar))"
#: The Style flyout: the one menu holding the style fields' select.
_FLYOUT = ".q-menu:has(.q-select)"

pytestmark = pytest.mark.ui


def _open_edge_menu(page: Page) -> None:
    point = page.evaluate(
        """(sel) => {
            const path = document.querySelector(sel);
            const pt = path.getPointAtLength(path.getTotalLength() * 0.5);
            const m = path.getScreenCTM();
            return { x: m.a*pt.x + m.c*pt.y + m.e, y: m.b*pt.x + m.d*pt.y + m.f };
        }""",
        _STYLED,
    )
    page.mouse.click(point["x"], point["y"], button="right")
    page.locator(f"{_POPUP} >> text=Style").first.hover()
    page.wait_for_selector(f"{_FLYOUT} >> text=Dash")


def _open(page: Page, harness) -> None:
    goto_ready(page, f"{harness}{_PATH}")
    page.wait_for_selector(_STYLED)
    wait_for_canvas_settled(page)
    _open_edge_menu(page)
