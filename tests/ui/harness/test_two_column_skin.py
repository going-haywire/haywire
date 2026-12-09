"""A multi-column skin's columns follow the flow direction.

Flipping only the pin sides under R2L strands each pin on the far side of its
own label: an inlet's pin protrudes from the card's right edge while its label
sits in the left column, and edges arriving from the right cross back over the
whole card to reach the column their labels live in.

The rule this pins down — "the inlet column is whichever side inlets' pins
protrude from" — is stated in docs/components/skins/skin-canon.md and applies
to any multi-column skin, not just SplitNodeSkin.
"""

from __future__ import annotations

import pytest
from playwright.sync_api import Page

from tests.ui.harness.nav import goto_ready, wait_for_canvas_settled

_PATH = "/graph-two-column"

pytestmark = pytest.mark.ui


def _open(page: Page, harness) -> None:
    goto_ready(page, f"{harness}{_PATH}")
    page.wait_for_selector("[data-node-id]")
    page.wait_for_selector(".connection-pin")
    wait_for_canvas_settled(page)


def _switch(page: Page, testid: str) -> None:
    page.click(f'[data-testid="{testid}"]')
    # Each pin carries the layout it was drawn for; the card redraws its columns with them.
    page.wait_for_function(
        """(layout) => {
            const pins = [...document.querySelectorAll('.split-node-card .connection-pin')];
            return pins.length > 0 && pins.every((p) => p.dataset.hwLayout === layout);
        }""",
        arg=testid.removeprefix("set-"),
    )
    wait_for_canvas_settled(page)


_COLUMNS = """() => [...document.querySelectorAll('.split-node-card .font-bold.hw-detail-label')]
    .map((heading) => heading.parentElement)
    .map((col) => ({ col, pin: col.querySelector('.connection-pin[data-pin-dir]') }))
    .filter(({ pin }) => pin)
    .map(({ col, pin }) => {
        const r = col.getBoundingClientRect();
        return { dir: pin.dataset.pinDir, x: r.left + r.width / 2 };
    })
    .sort((a, b) => a.x - b.x)"""


def _columns_in_order(page: Page) -> list[str]:
    """Each pin column, left to right on screen, named by the direction of the pins it holds.

    A column is told by its pins, not by its caption: the caption's words are free to change (CS-V6).
    """
    return [c["dir"] for c in page.evaluate(_COLUMNS)]


def _pin_side(page: Page, pin_dir: str) -> str:
    """Which card edge a pin of this direction offsets toward."""
    return page.evaluate(
        """(dir) => {
            const pin = [...document.querySelectorAll('.split-node-card .connection-pin')]
                .find(e => e.dataset.pinDir === dir);
            if (!pin) throw new Error('no pin with dir ' + dir);
            const s = getComputedStyle(pin);
            return ['left', 'right'].find(k => s[k] !== 'auto' && parseFloat(s[k]) < 0);
        }""",
        pin_dir,
    )


def _column_centre_x(page: Page, pin_dir: str) -> float:
    (x,) = [c["x"] for c in page.evaluate(_COLUMNS) if c["dir"] == pin_dir]
    return x


def _card_centre_x(page: Page) -> float:
    return page.evaluate(
        """() => {
            const r = document.querySelector('.split-node-card').getBoundingClientRect();
            return r.left + r.width / 2;
        }"""
    )


def test_the_fixture_really_uses_the_two_column_skin(page: Page, harness) -> None:
    """Guard the premise — otherwise this silently tests the default skin."""
    _open(page, harness)
    assert page.evaluate("() => !!document.querySelector('.split-node-card')")
    assert _columns_in_order(page) == ["inlet", "outlet"]


def test_the_fixture_renders_exactly_one_card(page: Page, harness) -> None:
    """The other half of the premise: ONE card, so the helpers can trust their scope.

    Every helper queries `.split-node-card` unscoped, so a duplicate card
    surfaces as a wrong column ORDER (`['inlet', 'inlet', 'outlet',
    'outlet']`) and points at the skin instead of at the duplicate. Asserting
    the count directly keeps the diagnosis on the real cause — `add_node_visual`
    used to orphan a rival card on a second NODE_ADDED.
    """
    _open(page, harness)
    assert page.evaluate("() => document.querySelectorAll('.split-node-card').length") == 1
    node_ids = page.evaluate(
        "() => [...document.querySelectorAll('[data-node-id]')].map(e => e.dataset.nodeId)"
    )
    assert len(set(node_ids)) == 1, f"one fixture node expected, saw {sorted(set(node_ids))}"


def test_l2r_puts_inputs_on_the_left(page: Page, harness) -> None:
    _open(page, harness)
    _switch(page, "set-l2r")
    assert _columns_in_order(page) == ["inlet", "outlet"]
    assert _pin_side(page, "inlet") == "left"


def test_r2l_swaps_the_columns_with_the_pins(page: Page, harness) -> None:
    _open(page, harness)
    _switch(page, "set-r2l")
    assert _pin_side(page, "inlet") == "right", "inlet pins should protrude right under r2l"
    assert _columns_in_order(page) == ["outlet", "inlet"], (
        "columns must follow the pins — leaving them in place strands each pin "
        "on the far side of its own label"
    )


@pytest.mark.parametrize(
    ("testid", "pin_dir"),
    [("set-l2r", "inlet"), ("set-l2r", "outlet"), ("set-r2l", "inlet"), ("set-r2l", "outlet")],
)
def test_each_column_sits_on_the_same_side_as_its_own_pins(page: Page, harness, testid, pin_dir) -> None:
    """The property that actually matters, stated directly."""
    _open(page, harness)
    _switch(page, testid)

    side = _pin_side(page, pin_dir)
    label_x = _column_centre_x(page, pin_dir)
    card_x = _card_centre_x(page)

    if side == "left":
        assert label_x < card_x, f"{testid}: the {pin_dir} column should be left of card centre"
    else:
        assert label_x > card_x, f"{testid}: the {pin_dir} column should be right of card centre"
