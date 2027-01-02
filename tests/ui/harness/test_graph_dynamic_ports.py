"""Ghost-fallback rendering test for dynamic ports (canvas.vue).

When a node removes a port that an edge is linked to, the edge must not vanish —
the canvas falls its endpoint back to the node's invisible ghost pin
(``root_out`` / ``root_in``) via _findPinInHierarchy, so the connection stays
visible and re-links when the real port returns. The graph engine already
covers the *data* side of this survival (tests/core/test_graph/test_edges.py);
this covers the canvas's *rendering* fallback, which lives only in the browser.

The /graph-dynamic route wires a DynamicPortProbeNode's ``dynamic_outlet_0`` to an
EdgeLinkProbeNode and exposes drop-port / restore-port buttons that change
``port_count`` (0 removes the dynamic outlets, 2 restores them).
"""

from __future__ import annotations

import pytest
from playwright.sync_api import Page

from tests.ui.harness.nav import goto_ready, wait_until
from tests.ui.harness.pin_edge import PIN_EDGE_JS

_PATH = "/graph-dynamic"

pytestmark = pytest.mark.ui


def _edge_start_screen(page: Page) -> dict:
    """Screen-space start point of the visible edge path (its outlet end)."""
    return page.evaluate(
        """() => {
            const path = document.querySelector(
                "#connection-svg path[data-edge-id]:not([id$='_hitarea'])");
            if (!path) return null;
            const pt = path.getPointAtLength(0);
            const m = path.getScreenCTM();
            return { x: m.a*pt.x + m.c*pt.y + m.e, y: m.b*pt.x + m.d*pt.y + m.f };
        }"""
    )


def _pin_screen(page: Page, id_prefix: str) -> dict | None:
    """Screen-space center of the first connection pin whose id starts with id_prefix."""
    return page.evaluate(
        """(prefix) => {
            const pin = [...document.querySelectorAll('.connection-pin')]
                .find(p => p.id.startsWith(prefix));
            if (!pin) return null;
            const r = pin.getBoundingClientRect();
            return { x: r.left + r.width/2, y: r.top + r.height/2 };
        }""",
        id_prefix,
    )


def _pin_edge_screen(page: Page, id_prefix: str) -> dict | None:
    """Screen-space point where an edge meets the first connection pin whose id starts with id_prefix."""
    return page.evaluate(
        """(prefix) => {%s
            const pin = [...document.querySelectorAll('.connection-pin')]
                .find(p => p.id.startsWith(prefix));
            if (!pin) return null;
            return pinEdge(pin, document.querySelector('#connection-svg').getScreenCTM());
        }"""
        % PIN_EDGE_JS,
        id_prefix,
    )


def _edge_count(page: Page) -> int:
    return page.evaluate(
        "() => new Set([...document.querySelectorAll('path[data-edge-id]')]"
        ".map(e => e.getAttribute('data-edge-id'))).size"
    )


def _has_pin(page: Page, id_prefix: str) -> bool:
    return _pin_screen(page, id_prefix) is not None


def _close(a: dict | None, b: dict | None, tol: float = 4.0) -> bool:
    assert a is not None and b is not None, "missing bounding box"  # noqa: PT018
    return abs(a["x"] - b["x"]) < tol and abs(a["y"] - b["y"]) < tol


def _edge_starts_at(page: Page, pin_prefix: str) -> bool:
    """Whether the one edge is drawn and starts at the edge of the pin *pin_prefix* names."""
    start, pin = _edge_start_screen(page), _pin_edge_screen(page, pin_prefix)
    return _edge_count(page) == 1 and start is not None and pin is not None and _close(start, pin)


def test_edge_falls_back_to_ghost_pin_then_reattaches(page: Page, harness):
    """Dropping the linked dynamic outlet moves the edge to the ghost outlet;
    restoring the port moves it back onto the real pin.
    """
    goto_ready(page, f"{harness}{_PATH}")
    page.wait_for_selector("#connection-svg path[data-edge-id]")
    assert wait_until(page, lambda: _edge_starts_at(page, "dynamic_outlet_0")), (
        "the edge is drawn from the dynamic outlet"
    )

    # Initially the edge renders at the real dynamic outlet.
    assert _edge_count(page) == 1
    assert _has_pin(page, "dynamic_outlet_0")
    start = _edge_start_screen(page)
    dyn_pin = _pin_edge_screen(page, "dynamic_outlet_0")
    assert _close(start, dyn_pin), f"edge should start at the dynamic pin's edge: {start} vs {dyn_pin}"

    # Drop the port (port_count → 0): the real outlet disappears...
    page.click('[data-testid="drop-port"]')
    assert wait_until(
        page,
        lambda: not _has_pin(page, "dynamic_outlet_0") and _edge_starts_at(page, "root_out@DynamicPort"),
    ), "the outlet goes and the edge moves to the ghost outlet"
    assert not _has_pin(page, "dynamic_outlet_0"), "dynamic outlet should be removed"
    # ...but the edge survives and now renders at the node's ghost outlet.
    assert _edge_count(page) == 1, "edge must survive port removal (ghost fallback)"
    ghost_pin = _pin_edge_screen(page, "root_out@DynamicPort")
    assert ghost_pin is not None, "ghost outlet pin should exist"
    start_dropped = _edge_start_screen(page)
    assert _close(start_dropped, ghost_pin), (
        f"edge should fall back to the ghost outlet's edge: {start_dropped} vs {ghost_pin}"
    )

    # Restore the port (port_count → 2): the real outlet returns and the edge
    # snaps back onto it.
    page.click('[data-testid="restore-port"]')
    assert wait_until(page, lambda: _edge_starts_at(page, "dynamic_outlet_0")), (
        "the edge goes back to the restored outlet"
    )
    assert _has_pin(page, "dynamic_outlet_0"), "dynamic outlet should be restored"
    assert _edge_count(page) == 1
    start_restored = _edge_start_screen(page)
    dyn_pin_again = _pin_edge_screen(page, "dynamic_outlet_0")
    assert _close(start_restored, dyn_pin_again), (
        f"edge should reattach to the restored pin's edge: {start_restored} vs {dyn_pin_again}"
    )
