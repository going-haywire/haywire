"""A slot's sash: the width a drag gives a slot outlasts the page's next render.

Asserted in a browser: the drag script writes the size into the DOM, and what undoes it
is Vue re-rendering the panel (.insights/feedback_nicegui42_style_reapplied.md).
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


def test_a_dragged_slot_keeps_its_width_through_a_render(page: Page, harness):
    """Since NiceGUI 4.2 a render writes the server's width back unless the drag stored its own."""
    goto_ready(page, f"{harness}/shell")
    sash = page.locator(_ACTION_SASH)
    expect(sash).to_be_visible()
    start = _width(page)

    box = sash.bounding_box()
    assert box is not None
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 60, y, steps=4)
    page.mouse.move(x + 120, y, steps=4)
    page.mouse.up()
    dragged = _width(page)
    assert dragged == pytest.approx(start + 120, abs=2)

    page.evaluate(_RERENDER_PANEL, _ACTION_PANEL[1:])
    expect(page.locator(_ACTION_PANEL)).to_have_attribute("data-rerendered", "1")
    assert _width(page) == pytest.approx(dragged, abs=1)
