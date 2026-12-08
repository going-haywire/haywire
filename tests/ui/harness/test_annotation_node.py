"""The annotation node in a browser: centred pins on four sides, hover-only slots, drops, text edit."""

from __future__ import annotations

import pytest
from playwright.sync_api import Page

from tests.ui.harness.nav import goto_ready, wait_for_canvas_settled

_PATH = "/graph-annotation"
_CANVAS = '.graph-canvas[data-testid="annotation-canvas"]'
_LINKED = 'path.hw-edge[data-edge-id*="[right_0]->"][data-edge-id*="[left_0]"]'


pytestmark = [pytest.mark.ui, pytest.mark.browser]


def _open(page: Page, harness) -> dict[str, str]:
    goto_ready(page, f"{harness}{_PATH}")
    page.wait_for_selector(_LINKED, state="attached")
    wait_for_canvas_settled(page)
    return {name: page.inner_text(f'[data-testid="note-{name}"]') for name in "abcd"}


def _pin(node_id: str, pin_id: str) -> str:
    return f'.connection-pin[data-node-id="{node_id}"][data-pin-id="{pin_id}"]'


def _geometry(page: Page, node_id: str, pin_id: str) -> dict:
    """The pin's centre, its card's rect, its computed visibility and its direction vector."""
    return page.evaluate(
        """(sel) => {
            const pin = document.querySelector(sel);
            if (!pin) return null;
            const r = pin.getBoundingClientRect();
            const c = pin.closest('.node-card').getBoundingClientRect();
            return {
                x: r.left + r.width / 2, y: r.top + r.height / 2,
                card: { left: c.left, right: c.right, top: c.top, bottom: c.bottom },
                visibility: getComputedStyle(pin).visibility,
                dir: [Number(pin.dataset.pinDirX), Number(pin.dataset.pinDirY)],
            };
        }""",
        _pin(node_id, pin_id),
    )


def _card_centre(page: Page, node_id: str) -> tuple[float, float]:
    box = page.evaluate(
        """(sel) => {
            const c = document.querySelector(sel).closest('.node-card').getBoundingClientRect();
            return { x: c.left + c.width / 2, y: c.top + c.height / 2 };
        }""",
        _pin(node_id, "top_0"),
    )
    return box["x"], box["y"]


def _start_drag(page: Page, node_id: str, pin_id: str) -> None:
    """Hover the card so its slots show, then click the pin to start an edge drag."""
    page.mouse.move(*_card_centre(page, node_id))
    g = _geometry(page, node_id, pin_id)
    assert g["visibility"] == "visible"
    page.mouse.click(g["x"], g["y"])
    page.wait_for_selector(f"{_CANVAS}.edge-dragging")


def _edge_ids(page: Page) -> list[str]:
    return page.evaluate(
        "() => [...new Set([...document.querySelectorAll('path.hw-edge[data-edge-id]')]"
        ".map(e => e.getAttribute('data-edge-id')))]"
    )


def test_slots_are_hidden_until_hover(page: Page, harness) -> None:
    ids = _open(page, harness)
    page.mouse.move(5, 5)
    assert _geometry(page, ids["a"], "left_0")["visibility"] == "hidden"

    page.mouse.move(*_card_centre(page, ids["a"]))
    assert _geometry(page, ids["a"], "left_0")["visibility"] == "visible"
    assert _geometry(page, ids["b"], "left_0")["visibility"] == "hidden"


def test_slots_show_on_every_note_during_an_edge_drag(page: Page, harness) -> None:
    ids = _open(page, harness)
    _start_drag(page, ids["a"], "right_0")
    assert _geometry(page, ids["b"], "top_0")["visibility"] == "visible"

    page.keyboard.press("Escape")
    page.wait_for_selector(f"{_CANVAS}:not(.edge-dragging)")
    page.mouse.move(5, 5)
    assert _geometry(page, ids["b"], "top_0")["visibility"] == "hidden"


def test_a_hidden_slot_is_a_drop_candidate(page: Page, harness) -> None:
    ids = _open(page, harness)
    _start_drag(page, ids["a"], "right_0")
    target = _geometry(page, ids["b"], "left_0")
    page.mouse.move(target["x"] - 20, target["y"], steps=4)
    page.mouse.move(target["x"], target["y"], steps=2)
    slot = _pin(ids["b"], "left_0")
    page.wait_for_selector(f"{slot}.connection-valid, {slot}.connection-compatible", timeout=10_000)


def test_double_click_edits_the_text_in_place(page: Page, harness) -> None:
    ids = _open(page, harness)
    x, y = _card_centre(page, ids["a"])
    page.mouse.dblclick(x, y)
    area = page.wait_for_selector("textarea", timeout=10_000)
    assert area is not None
    assert area.input_value() == "hello"
    area.fill("a\nb")
    area.press("Control+Enter")
    page.wait_for_function(
        """(sel) => {
            const card = document.querySelector(sel)?.closest('.node-card');
            return !!card && card.innerText.includes('a\\nb');
        }""",
        arg=_pin(ids["a"], "top_0"),
        timeout=5000,
    )
