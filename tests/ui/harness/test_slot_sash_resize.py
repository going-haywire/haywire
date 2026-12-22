"""A slot's sash: the width a drag gives a slot outlasts the page's next render and a fold.

Asserted in a browser: the drag script writes the size into the DOM, and what undoes it
is Vue re-rendering the panel, or the server sending the panel again
(.insights/feedback_nicegui42_style_reapplied.md).
"""

from __future__ import annotations

import pytest
from playwright.sync_api import Page, expect

from tests.ui.harness.nav import goto_ready

pytestmark = pytest.mark.ui

_ACTION_PANEL = "#hw-slot-action"
_ACTION_SASH = ".hw-area-divider-left"

# Re-render the panel as any server message that touches it does: change a prop in NiceGUI's
# element store, which Vue tracks. The panel's DOM id is the shell's, so it is found by props.
_RERENDER_PANEL = """
(domId) => {
    const elements = mounted_app.elements;
    const id = Object.keys(Vue.toRaw(elements)).find((k) => elements[k].props?.id === domId);
    elements[id].props['data-rerendered'] = '1';
}
"""


def _width(page: Page) -> float:
    return page.locator(_ACTION_PANEL).evaluate("(el) => el.getBoundingClientRect().width")


def _drag_sash(page: Page, dx: float) -> None:
    sash = page.locator(_ACTION_SASH)
    expect(sash).to_be_visible()
    box = sash.bounding_box()
    assert box is not None
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + dx / 2, y, steps=4)
    page.mouse.move(x + dx, y, steps=4)
    page.mouse.up()


def test_a_dragged_slot_keeps_its_width_through_a_render(page: Page, harness):
    """Since NiceGUI 4.2 a render writes the server's width back unless the drag stored its own."""
    goto_ready(page, f"{harness}/shell")
    start = _width(page)

    _drag_sash(page, 120)
    dragged = _width(page)
    assert dragged == pytest.approx(start + 120, abs=2)

    page.evaluate(_RERENDER_PANEL, _ACTION_PANEL[1:])
    expect(page.locator(_ACTION_PANEL)).to_have_attribute("data-rerendered", "1")
    assert _width(page) == pytest.approx(dragged, abs=1)


def test_a_dragged_slot_keeps_its_width_when_folded_and_opened(page: Page, harness):
    """The server sends the panel again on a fold; it must carry the dragged width, not the first."""
    goto_ready(page, f"{harness}/shell")
    start = _width(page)
    _drag_sash(page, 120)
    dragged = _width(page)
    assert dragged == pytest.approx(start + 120, abs=2)

    # A click on the active rail icon folds the slot, a second one opens it again.
    icon = page.locator('[data-hw-slot="action"] .hw-icon-bar-tabs [aria-selected="true"]')
    icon.click()
    expect(page.locator(_ACTION_PANEL)).to_be_hidden()
    icon.click()
    expect(page.locator(_ACTION_PANEL)).to_be_visible()
    assert _width(page) == pytest.approx(dragged, abs=1)
