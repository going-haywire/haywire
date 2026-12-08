"""Browser tests for ``AccessGate``, the page's level-mode gate on canvas cards and panels.

Drives the ``/access-gate`` harness route: a session scope column with an
unstamped input, one stamped ``operate``, one stamped ``edit`` and a select
stamped ``edit``, and, on a canvas, a Group card whose number widget is a card
input and a Chip Field Probe with an operable select. F8, F9 and F10 move the
session mode and the canvas to ``view``, ``operate`` and ``edit``.
"""

from __future__ import annotations

import pytest
from playwright.sync_api import Page, expect

from tests.ui.harness.nav import goto_ready, wait_for_canvas_settled

_PATH = "/access-gate"
_KEYS = {"view": "F8", "operate": "F9", "edit": "F10"}

pytestmark = pytest.mark.ui


def _open(page: Page, harness, mode: str = "view") -> str:
    """Open the page in ``mode``; return the Group card's id."""
    goto_ready(page, f"{harness}{_PATH}?mode={mode}")
    page.wait_for_selector("[data-node-enterable] .number-drag__center")
    wait_for_canvas_settled(page)
    _wait_for_mode(page, mode)
    return page.locator('[data-testid="access-card-id"]').get_attribute("data-node") or ""


def _wait_for_mode(page: Page, mode: str) -> None:
    page.wait_for_function(
        """(mode) => document.documentElement.dataset.hwSessionMode === mode
            && document.querySelector('[data-hw-level-mode]').dataset.hwLevelMode === mode""",
        arg=mode,
    )


def _switch(page: Page, mode: str) -> None:
    page.keyboard.press(_KEYS[mode])
    _wait_for_mode(page, mode)


def _field(page: Page, testid: str) -> str:
    """A selector for the native input of the panel field ``testid`` (QInput puts the props on it)."""
    return f'input[data-testid="{testid}"]'


def _stamped(page: Page, testid: str) -> dict:
    """The panel field ``testid``'s computed opacity (on its root) and its native input's pointer-events."""
    return page.evaluate(
        """(sel) => {
            const native = document.querySelector(sel);
            return {
                opacity: getComputedStyle(native.closest('.q-field')).opacity,
                pointer: getComputedStyle(native).pointerEvents,
            };
        }""",
        _field(page, testid),
    )


def _focused(page: Page, selector: str) -> bool:
    """Whether keyboard focus is on or inside ``selector``, once pending focus moves have run."""
    return page.evaluate(
        """async (sel) => {
            await new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
            const el = document.querySelector(sel);
            return !!el && el.contains(document.activeElement);
        }""",
        selector,
    )


def _card_widget(card_id: str) -> str:
    return f'[data-node-id="{card_id}"] .number-drag'


def _focus(page: Page, selector: str) -> None:
    """Focus the first focusable element in ``selector`` from script, as a programmatic focus would."""
    page.evaluate(
        "(sel) => { const el = document.querySelector(sel); (el.matches('[tabindex], input') ? el"
        " : el.querySelector('[tabindex=\"0\"], input')).focus(); }",
        selector,
    )


def test_unstamped_panel_widget_stays_live_in_view(page: Page, harness):
    _open(page, harness, "view")

    assert _stamped(page, "free-input") == {"opacity": "1", "pointer": "auto"}
    page.locator(_field(page, "free-input")).click()
    page.keyboard.type("abc")
    assert page.locator(_field(page, "free-input")).input_value() == "abc"


def test_lock_while_focused_blurs_the_panel_field(page: Page, harness):
    _open(page, harness, "edit")
    field = page.locator(_field(page, "edit-input"))
    field.click()
    page.keyboard.type("ab")

    _switch(page, "view")
    page.keyboard.type("cd")

    assert not _focused(page, _field(page, "edit-input"))
    assert field.input_value() == "ab"


def test_view_card_input_takes_no_keyboard_focus(page: Page, harness):
    card_id = _open(page, harness, "view")

    _focus(page, _card_widget(card_id))

    assert not _focused(page, _card_widget(card_id))


def test_lock_while_focused_blurs_the_card_input(page: Page, harness):
    card_id = _open(page, harness, "edit")
    _focus(page, _card_widget(card_id))
    assert _focused(page, _card_widget(card_id))

    _switch(page, "view")

    assert not _focused(page, _card_widget(card_id))


_PARITY_JS = """
(record) => {
    const els = [...document.querySelectorAll(
        '.ui-node-slot *, [data-hw-mode-scope="session"], [data-hw-mode-scope="session"] *')];
    if (record) {
        window.__hwBaseline = new WeakMap(els.map((el) => [el, getComputedStyle(el).pointerEvents]));
    }
    const describe = (el) => `${el.tagName.toLowerCase()}.${[...el.classList].join('.')}`
        + ` requires=${[...(el.closest('.hw-requires')?.classList ?? [])].join('.')}`;
    const unknown = els.filter((el) => !window.__hwBaseline.has(el)).length;
    // An element its own rules make inert in edit (a focus helper) stays inert: the gate only adds none.
    const mismatches = els
        .filter((el) => {
            const none = getComputedStyle(el).pointerEvents === 'none';
            const own = window.__hwBaseline.get(el) === 'none';
            return none !== (window.hwAccess.isGated(el) || own);
        })
        .map(describe);
    const gated = els.filter((el) => window.hwAccess.isGated(el)).length;
    const inert = els.filter((el) => window.__hwBaseline.get(el) === 'none').map(describe);
    return { count: els.length, unknown, gated, mismatches, inert };
}
"""


# Nested stamps, outer to inner, each ending in a leaf span: the strictest stamp decides.
_NESTS = {
    "view-edit": ("view", "edit"),
    "operate-view": ("operate", "view"),
    "view-bogus": ("view", "bogus"),
}

_NEST_JS = """
([selector, nests]) => {
    const host = document.querySelector(selector);
    for (const [name, stamps] of Object.entries(nests)) {
        let parent = host;
        for (const stamp of stamps) {
            const el = document.createElement('div');
            el.classList.add('hw-requires', `hw-requires-${stamp}`);
            parent.appendChild(el);
            parent = el;
        }
        const leaf = document.createElement('span');
        leaf.dataset.hwNest = name;
        leaf.textContent = name;
        parent.appendChild(leaf);
    }
}
"""


def _nest(page: Page, selector: str) -> None:
    """Append the ``_NESTS`` fixtures to the first element matching ``selector``."""
    page.evaluate(_NEST_JS, [selector, _NESTS])


def test_css_and_isGated_agree(page: Page, harness):
    card_id = _open(page, harness, "edit")
    _nest(page, f'[data-node-id="{card_id}"] .ui-node-slot')
    _nest(page, '[data-hw-mode-scope="session"]')
    baseline = page.evaluate(_PARITY_JS, True)
    assert baseline["count"] > 20
    assert baseline["gated"] == 0
    assert baseline["mismatches"] == []
    # Elements inert by their own rules (Quasar field labels, the number widget's display)
    # are masked below; keep them few, so the mask cannot hide the gate's own work.
    assert len(baseline["inert"]) <= 12, baseline["inert"]

    for mode in ("operate", "view", "edit"):
        _switch(page, mode)
        result = page.evaluate(_PARITY_JS, False)
        assert result["unknown"] == 0, mode
        assert result["mismatches"] == [], mode
        if mode != "edit":
            assert result["gated"] > 0, mode


def _card_select(page: Page, *, chips: bool) -> str:
    """The Chip Field Probe's chip select or its plain select; the factory stamps both operable."""
    node_id = page.locator('[data-testid="access-chips-id"]').get_attribute("data-node")
    which = ".q-select--with-chips" if chips else ".q-select:not(.q-select--with-chips)"
    return f'[data-node-id="{node_id}"] {which}'


def test_an_operator_opens_an_operable_card_select_by_its_arrow(page: Page, harness):
    _open(page, harness, "operate")

    page.locator(_card_select(page, chips=False)).locator(".q-field__append").click()

    expect(page.locator(".q-menu")).to_be_visible()
