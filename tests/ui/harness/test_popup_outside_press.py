"""An open context menu takes no input outside its card: a press there closes it and reaches the page."""

from __future__ import annotations

import pytest
from playwright.sync_api import Page

from tests.ui.harness.nav import goto_ready, wait_for_canvas_settled
from tests.ui.harness.test_edge_style_menu import _PATH, _STYLED, _open_edge_menu

pytestmark = pytest.mark.ui


def _open(page: Page, harness) -> dict:
    """Open the styled edge's menu; return a point on the empty canvas, away from it."""
    goto_ready(page, f"{harness}{_PATH}")
    page.wait_for_selector(_STYLED)
    wait_for_canvas_settled(page)
    _open_edge_menu(page)
    return _empty_canvas_point(page)


def _empty_canvas_point(page: Page) -> dict:
    """The first point on screen, scanning from the bottom right, whose topmost element is
    the canvas itself: no node, edge, menu or overlay.
    """
    point = page.evaluate(
        """() => {
            for (let y = window.innerHeight - 20; y > 0; y -= 20) {
                for (let x = window.innerWidth - 20; x > 0; x -= 20) {
                    const el = document.elementFromPoint(x, y);
                    const onCanvas = el && el.closest('[data-canvas-ready]');
                    if (onCanvas && !el.closest('[data-node-id], .hw-edge, .hw-popup-overlay')) {
                        return { x, y };
                    }
                }
            }
            return null;
        }"""
    )
    assert point is not None, "no empty canvas on screen"
    return point
