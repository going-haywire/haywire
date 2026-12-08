"""LayoutDirection changes must re-aim AND repaint existing edges.

Two defects this file locks down, both invisible to the Python tiers because
they live entirely in canvas.vue's edge cache:

1. ``_createEdge`` captured each pin's direction vector once and ``_updateEdge``
   refreshed position and colour but not the vector. That was safe only while
   every node was left-to-right; after a switch to r2l an outlet's edge left the
   pin pointing back into its own node.
2. ``_syncNodeRedraw`` re-attached the hover observer but never redrew the
   node's edges. The redraw replaces the pin elements, so edges kept describing
   DOM that no longer existed until some incidental trigger — a hover, a drag —
   refreshed them.
"""

from __future__ import annotations

import pytest
from playwright.sync_api import Page
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from tests.ui.harness.nav import goto_ready, wait_for_canvas_settled
from tests.ui.harness.pin_edge import PIN_EDGE_JS

_PATH = "/graph-layout"

pytestmark = pytest.mark.ui


def _pin(page: Page, node_fragment: str, pin_id: str) -> dict:
    """Direction vector, centre and edge point of one pin, read from the live DOM.

    ``x``/``y`` (centre) and ``ex``/``ey`` (where an edge end sits) are in the
    SVG space the edge path is authored in (screen coords divided by zoom,
    relative to the svg rect) — the same transform ``_getPinPosition`` applies —
    so they are directly comparable to the `M x y` of a path `d` attribute. Raw
    ``getBoundingClientRect`` values are NOT.
    """
    return page.evaluate(
        """([frag, pinId]) => {%s
            const pin = [...document.querySelectorAll('.connection-pin')]
                .find(e => e.id.includes(frag) && e.dataset.pinId === pinId);
            if (!pin) throw new Error('pin not found: ' + frag + '/' + pinId);
            const r = pin.getBoundingClientRect();
            const svg = document.querySelector('.connection-svg');
            const s = svg.getBoundingClientRect();
            const canvas = document.querySelector('.graph-canvas');
            // Mirror _transformScreenToSVG: undo the pan/zoom transform.
            const t = canvas ? getComputedStyle(canvas).transform : 'none';
            const zoom = t && t !== 'none' ? new DOMMatrix(t).a : 1;
            const e = pinEdge(pin, svg.getScreenCTM());
            return {
                dirX: parseFloat(pin.dataset.pinDirX),
                dirY: parseFloat(pin.dataset.pinDirY),
                layout: pin.dataset.hwLayout,
                x: (r.left + r.width / 2 - s.left) / zoom,
                y: (r.top + r.height / 2 - s.top) / zoom,
                ex: (e.x - s.left) / zoom,
                ey: (e.y - s.top) / zoom,
            };
        }"""
        % PIN_EDGE_JS,
        [node_fragment, pin_id],
    )


def _edge_first_control_point(page: Page) -> dict:
    """Parse `M x y C c1x c1y, ...` off the single edge path."""
    return page.evaluate(
        """() => {
            const path = document.querySelector('path[data-edge-id]');
            if (!path) throw new Error('no edge path');
            const d = path.getAttribute('d');
            const m = d.match(/M ([\\d.-]+) ([\\d.-]+) C ([\\d.-]+) ([\\d.-]+)/);
            if (!m) throw new Error('unparsable path: ' + d);
            return {
                startX: parseFloat(m[1]), startY: parseFloat(m[2]),
                c1x: parseFloat(m[3]), c1y: parseFloat(m[4]),
            };
        }"""
    )


def _open(page: Page, harness) -> None:
    goto_ready(page, f"{harness}{_PATH}")
    page.wait_for_selector("[data-node-id]")
    page.wait_for_selector("path[data-edge-id]")
    wait_for_canvas_settled(page)


_SWITCH_SETTLED_JS = (
    """([layout, stillMs]) => {%s
    const pins = [...document.querySelectorAll('.connection-pin')];
    const path = document.querySelector('path[data-edge-id]');
    if (!path || !pins.length || pins.some(p => p.dataset.hwLayout !== layout)) {
        window.__hwSwitch = null;
        return false;
    }
    const ctm = path.getScreenCTM();
    const end = (len) => {
        const p = path.getPointAtLength(len);
        return new DOMPoint(p.x, p.y).matrixTransform(ctm);
    };
    const exec = (frag) => pins.find(p => p.id.includes(frag) && p.dataset.pinId === 'exec');
    const near = (a, b) => Math.hypot(a.x - b.x, a.y - b.y) < 2;
    const onPins = near(end(0), pinEdge(exec('BeginPlayProbeNode'), ctm))
        && near(end(path.getTotalLength()), pinEdge(exec('PrintProbeNode'), ctm));
    const boxes = [...document.querySelectorAll('.node-card, .connection-pin')].map(e => {
        const r = e.getBoundingClientRect();
        return [r.left, r.top, r.width, r.height];
    });
    const snap = JSON.stringify([path.getAttribute('d'), boxes]);
    const now = performance.now(), last = window.__hwSwitch;
    if (!onPins || !last || last.snap !== snap) {
        window.__hwSwitch = { snap, since: now };
        return false;
    }
    return now - last.since >= stillMs;
}"""
    % PIN_EDGE_JS
)


def _switch(page: Page, testid: str) -> None:
    """Switch the graph's direction and wait until every pin, card and the edge has settled in it."""
    page.click(f'[data-testid="{testid}"]')
    # The new pins land before the redraw sync that refreshes the edge, which then
    # follows the card for 300 ms; so wait for all three. Only reads the DOM: no
    # hover, no drag, no other incidental trigger may refresh the edge for the redraw.
    try:
        page.wait_for_function(_SWITCH_SETTLED_JS, arg=[testid.removeprefix("set-"), 150], timeout=5000)
    except PlaywrightTimeoutError:
        pass  # the test's own assertion reports what is there


def test_outlet_vector_flips_with_the_graph_direction(page: Page, harness) -> None:
    _open(page, harness)
    before = _pin(page, "BeginPlayProbeNode", "exec")
    assert before["dirX"] == 1, "outlet should point +X under the default l2r"

    _switch(page, "set-r2l")

    after = _pin(page, "BeginPlayProbeNode", "exec")
    assert after["layout"] == "r2l"
    assert after["dirX"] == -1, "outlet must point -X under r2l"


def test_edge_control_point_follows_the_flipped_outlet(page: Page, harness) -> None:
    """The regression: a cached vector leaves the curve aiming the old way."""
    _open(page, harness)
    start = _edge_first_control_point(page)
    assert start["c1x"] > start["startX"], "l2r: first control point extends +X"

    _switch(page, "set-r2l")

    flipped = _edge_first_control_point(page)
    assert flipped["c1x"] < flipped["startX"], (
        "r2l: the outlet's control point must extend -X — a stale cached vector "
        "leaves the edge doubling back into its own node"
    )


def test_edge_endpoint_tracks_the_moved_pin_without_a_hover(page: Page, harness) -> None:
    """Wrinkle 2: the redraw sync must repaint edges by itself."""
    _open(page, harness)
    _switch(page, "set-r2l")

    pin = _pin(page, "BeginPlayProbeNode", "exec")
    path = _edge_first_control_point(page)
    # The edge must start at the pin's CURRENT screen position. Without the
    # redraw-triggered update it still starts where the pin used to be, which
    # after an l2r->r2l flip is the far side of the card.
    assert abs(path["startX"] - pin["ex"]) < 12, (
        f"edge start {path['startX']:.1f} should track the pin's edge {pin['ex']:.1f}"
    )
    assert abs(path["startY"] - pin["ey"]) < 12


def test_vertical_switch_reaims_both_ends(page: Page, harness) -> None:
    _open(page, harness)
    _switch(page, "set-t2b")

    outlet = _pin(page, "BeginPlayProbeNode", "exec")
    inlet = _pin(page, "PrintProbeNode", "exec")
    assert outlet["layout"] == "t2b"
    assert (outlet["dirX"], outlet["dirY"]) == (0, 1), "t2b outlet points +Y"
    assert (inlet["dirX"], inlet["dirY"]) == (0, -1), "t2b inlet points -Y"

    path = _edge_first_control_point(page)
    assert abs(path["c1x"] - path["startX"]) < 1e-6, "vertical: control point must not extend on X"
    assert path["c1y"] > path["startY"], "t2b: outlet control point extends +Y"
