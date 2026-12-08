"""Browser tests for the node-sizing feature (host-slot size + resize gadget).

Drives the full editor stack via the ``/graph-size`` harness route (one node on
a real GraphCanvasManager). Covers the browser-only behaviours:

- ``UINode._apply_size`` writes a manual axis to the ``.ui-node-slot`` host slot
  as a MINIMUM (``min-width``/``min-height``): the node draws at the user size,
  but content needing more space expands it — nothing is ever clipped. An auto
  axis carries no inline size.
- The single-node 8-handle resize gadget in ``canvas.vue`` appears for a
  single-node selection, and dragging the right grip sets the width minimum and
  emits ``userResizeEnd`` (committed by ``process_resize_end``).

Assertions read the DOM (slot bounding box / inline style) rather than server
props, so no extra props endpoint is needed — the applied slot geometry is the
observable outcome of the whole write-back path.
"""

from __future__ import annotations

import pytest
from playwright.sync_api import Page

from tests.ui.harness.nav import goto_ready, wait_for_canvas_settled, wait_until
from tests.ui.harness.probe import attr
from tests.ui.harness.probe import box as probe_box

_PATH = "/graph-size"

pytestmark = pytest.mark.ui


def _node_id(page: Page) -> str:
    return attr(page, "#size-node-id", "data-node")


def _slot_box(page: Page, node_id: str) -> dict:
    """The node's .ui-node-slot host slot geometry.

    ``width``/``height`` are offsetWidth/offsetHeight — content-space LAYOUT px
    (zoom-independent), which is the space size props live in. ``sx``/``sy`` are
    the screen-space top-left (for mouse targeting through the zoom transform).
    """
    return page.evaluate(
        """(nid) => {
            const container = document.querySelector(`[data-node-id="${nid}"]`);
            const slot = container && container.querySelector('.ui-node-slot');
            if (!slot) return null;
            const r = slot.getBoundingClientRect();
            return { sx: r.left, sy: r.top, width: slot.offsetWidth, height: slot.offsetHeight };
        }""",
        node_id,
    )


def _slot_style(page: Page, node_id: str) -> str:
    return page.evaluate(
        """(nid) => {
            const container = document.querySelector(`[data-node-id="${nid}"]`);
            const slot = container && container.querySelector('.ui-node-slot');
            return slot ? slot.style.cssText : '';
        }""",
        node_id,
    )


#: Whether the canvas hands a grip's hit area to a pin under the pointer now: no pan burst is under
#: way (``_syncGripPassthrough`` skips one, and the burst lapses 150 ms after the canvas last moved).
_GRIPS_HAND_OVER = """() => {
    for (let i = 0; i < 5000; i++) {
        const c = getElement(i);
        if (c && typeof c._syncGripPassthrough === 'function') {
            return performance.now() >= (c._panBurstUntil || 0);
        }
    }
    throw new Error('no graph canvas');
}"""


def _open(page: Page, harness) -> None:
    goto_ready(page, f"{harness}{_PATH}")
    page.wait_for_selector("[data-node-id]")
    page.wait_for_selector(".ui-node-slot")
    wait_for_canvas_settled(page)


def test_drag_right_grip_sets_width_minimum(page: Page, harness):
    """Dragging the right grip widens the slot (manual_width minimum) and it persists."""
    _open(page, harness)
    nid = _node_id(page)

    box = _slot_box(page, nid)
    page.mouse.click(box["sx"] + 30, box["sy"] + 14)
    page.wait_for_selector('.hw-resize-grip[data-handle="right"]')

    before = _slot_box(page, nid)
    grip = probe_box(page.locator('.hw-resize-grip[data-handle="right"]'), "right grip")
    gx, gy = grip["x"] + grip["width"] / 2, grip["y"] + grip["height"] / 2

    page.mouse.move(gx, gy)
    page.mouse.down()
    page.mouse.move(gx + 60, gy, steps=5)
    page.mouse.up()
    # commit → set_property → subscriber restyles slot
    wait_until(
        page,
        lambda: "min-width" in _slot_style(page, nid)
        and _slot_box(page, nid)["width"] > before["width"] + 20,
    )

    after = _slot_box(page, nid)
    assert after["width"] > before["width"] + 20, (
        f"right-grip drag did not widen the slot: before={before} after={after}"
    )
    style = _slot_style(page, nid)
    assert "min-width" in style, f"resized slot missing min-width: {style!r}"
    assert "overflow" not in style, f"resized slot must not clip: {style!r}"


# NOTE: the "shrink below floor → return to auto" behaviour is not covered here —
# this route's node compresses to ~1px, so it has no floor to hit. A synthetic
# floor DOES exist now: test_widget_size_box.py hosts a 1280x720 replaced element
# (a hand-injected sized div did not survive the card's flex intrinsic-sizing;
# an <img> does, because a replaced element's natural size wins) and measures the
# floor the way canvas.vue does — in MANUAL mode, since `auto` just reads the
# skin's 384px max-w-sm clamp whatever the content is. Extend that route if the
# commit-side recompose (per-axis floor detection → size_adapt) ever needs
# browser coverage; it is a few lines of pure comparison in onResizeGripDown.


def test_pins_stay_clickable_under_the_resize_grips(page: Page, harness):
    """A pin under an edge grip must still receive the mousedown.

    The gadget paints ABOVE the node — it has to, or the edge grips are not
    hit-testable at all — and the edge grips span the card border for the
    node's whole height. That is exactly where pins live: they straddle the
    border by design, so on any node with pins the two overlap and no offset
    separates them.

    z-index cannot arbitrate. A pin's ``z-index: 10000`` is trapped inside the
    selected node's own stacking context (``.node-selected`` is
    ``z-index: 1000``), so it orders the pin only WITHIN its node, never
    against the gadget — a sibling of that node's container. ``canvas.vue``
    therefore hands the grips' hit area back to a hovered pin
    (``_syncGripPassthrough``).

    Without that handover the node still resizes and still looks right, and
    every other test here passes — the only symptom is that connections can no
    longer be drawn from half the pins. Hence this test.
    """
    _open(page, harness)
    nid = _node_id(page)

    box = _slot_box(page, nid)
    page.mouse.click(box["sx"] + 30, box["sy"] + 14)
    page.wait_for_selector('.hw-resize-grip[data-handle="right"]')

    # Record what each mousedown actually lands on, at the document level.
    page.evaluate(
        """() => {
            window.__hwSeen = [];
            document.addEventListener('mousedown', (e) => {
                const t = e.target;
                window.__hwSeen.push(
                    t.classList.contains('connection-pin') ? 'pin'
                    : (t.dataset && t.dataset.handle) ? 'grip' : 'other');
            }, true);
        }"""
    )

    pins = page.evaluate(
        """() => [...document.querySelectorAll('.connection-pin')]
            .filter(p => !('pinGhost' in p.dataset))
            .map(p => { const r = p.getBoundingClientRect();
                        return {id: p.dataset.pinId,
                                x: r.left + r.width / 2, y: r.top + r.height / 2}; })"""
    )
    assert pins, "fixture node exposes no real pins — nothing to overlap"

    for pin in pins:
        page.wait_for_function(_GRIPS_HAND_OVER)
        page.mouse.move(pin["x"], pin["y"])  # hover first: the handover is on mousemove
        page.mouse.down()
        page.mouse.up()

    seen = page.evaluate("() => window.__hwSeen")
    assert seen, f"no mousedown reached any target for pins {[p['id'] for p in pins]}"
    assert all(t == "pin" for t in seen), (
        f"a grip swallowed a pin's mousedown: {seen} for pins "
        f"{[p['id'] for p in pins]} — connections cannot be drawn from those pins"
    )

    # And the node must not have been resized by any of that.
    assert _slot_style(page, nid) == "", f"clicking a pin started a resize: {_slot_style(page, nid)!r}"
