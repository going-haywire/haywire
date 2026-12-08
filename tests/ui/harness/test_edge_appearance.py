"""Edge appearance in the browser: width, selection, hit area, state colours and arrow heads.

Everything here lives in canvas.vue's stylesheet and path math, which the
Python tiers cannot see. Colours are compared against fixed token values the
harness page sets on :root.
"""

from __future__ import annotations

import pytest
from playwright.sync_api import Page

from haywire.core.edge.arrow_heads import DEFAULT_HEAD_SIZE
from tests.ui.harness.nav import goto_ready, wait_for_canvas_settled
from tests.ui.harness.pin_edge import PIN_EDGE_JS

_PATH = "/graph-edge-appearance"

_DATA = 'path.hw-edge[data-edge-id*="[result]->"]'
_CONTROL = 'path.hw-edge[data-edge-id*="[exec]->"]'

pytestmark = pytest.mark.ui


def _open(page: Page, harness) -> None:
    goto_ready(page, f"{harness}{_PATH}")
    page.wait_for_selector(_DATA)
    wait_for_canvas_settled(page)


#: What each graph-default button changes: the canvas var it sets on every edge, and that var's value.
_EXPECTED_VAR = {
    "set-width-4": ("--hw-edge-width", "4px"),
    "set-arrow-open": ("--hw-edge-head", f"-open-{DEFAULT_HEAD_SIZE})"),
    "set-arrow-ring": ("--hw-edge-head", f"-circle_hollow-{DEFAULT_HEAD_SIZE})"),
    "set-arrow-none": ("--hw-edge-head", "none"),
    "set-arrow-size-xl": ("--hw-edge-head", "-open-xl)"),
}


def _click(page: Page, testid: str) -> None:
    """Click a graph-default button and wait until the canvas applied it.

    The canvas sets the var and re-lays-out its paths in the same update, so once the
    var reads the new value the paths are drawn with it too.
    """
    var, expected = _EXPECTED_VAR[testid]
    page.click(f'[data-testid="{testid}"]')
    page.wait_for_function(
        """([sel, v, want]) => {
            const value = getComputedStyle(document.querySelector(sel)).getPropertyValue(v).trim();
            return value === want || value.endsWith(want);
        }""",
        arg=[_DATA, var, expected],
        timeout=5000,
    )
    page.evaluate("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")


def _pin(page: Page, selector: str, end: str) -> dict:
    """The pin at the edge's inlet or outlet end, in SVG coordinates.

    Its centre (``x``/``y``), its ``edge`` point (where an end without a head
    sits) and ``half``, the distance between the two.
    """
    return page.evaluate(
        """([sel, end]) => {%s
            const path = document.querySelector(sel);
            const m = /^(.*)\\[(.*)\\]->(.*)\\[(.*)\\]$/.exec(path.dataset.edgeId);
            const pin = document.getElementById(end === 'inlet' ? `${m[4]}@${m[3]}` : `${m[2]}@${m[1]}`);
            const ctm = path.getScreenCTM();
            const toSvg = (p) => new DOMPoint(p.x, p.y).matrixTransform(ctm.inverse());
            const r = pin.getBoundingClientRect();
            const c = toSvg({ x: r.left + r.width / 2, y: r.top + r.height / 2 });
            const e = toSvg(pinEdge(pin, ctm));
            return {
                x: c.x, y: c.y,
                edge: { x: e.x, y: e.y },
                half: Math.hypot(e.x - c.x, e.y - c.y),
            };
        }"""
        % PIN_EDGE_JS,
        [selector, end],
    )
