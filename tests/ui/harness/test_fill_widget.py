"""The FILL widget, driven through a real browser.

FILL ships in haybale-example as a worked compound type with a custom editor
(see ADR-0030 for why it is not a node prop). These cover what headless tests
cannot: the value is assembled by the *browser* out of several Quasar controls,
and the widget's layout has repeatedly been the thing that broke — a number
clipped to nothing, a swatch collapsing, a row overflowing its panel.

The page echoes the fill's rendered CSS (see the ``/fill-widget`` route), so
assertions are about what the model holds, not what a control displays.
"""

from __future__ import annotations

import pytest
from playwright.sync_api import Page, expect

from tests.ui.harness.nav import goto_ready

_PATH = "/fill-widget"

pytestmark = pytest.mark.ui


def _echo(page: Page):
    return page.locator('[data-testid="echo-fill"]')


def _set_kind(page: Page, label: str) -> None:
    """Switch to the gradient kind *label* and wait for the server to redraw the stops.

    The redraw replaces every stop row, so a row measured before it can be gone by
    the time it is read. Only a gradient has a second stop.
    """
    page.locator("[data-fill-kind]").first.click()
    page.get_by_role("option", name=label).click()
    expect(_echo(page)).to_contain_text(f"{label.lower()}-gradient")
    expect(page.locator('[data-fill-stop="1"]')).to_be_visible()


def test_switching_to_linear_produces_a_gradient(page: Page, harness):
    """The capability FILL exists for: a per-node gradient, from the UI.

    Solid carries one stop; a gradient needs two, so the widget promotes the
    lone stop rather than opening on something that cannot render as a
    gradient.
    """
    goto_ready(page, f"{harness}{_PATH}")
    page.wait_for_selector("[data-field]")

    _set_kind(page, "Linear")

    expect(_echo(page)).to_contain_text("linear-gradient")
    # Two stops, not one: a one-stop gradient is invalid CSS, so the widget
    # promotes the lone stop when solid becomes a gradient.
    assert _echo(page).inner_text().count("%") == 2


def test_switching_to_radial_produces_a_radial_gradient(page: Page, harness):
    goto_ready(page, f"{harness}{_PATH}")
    page.wait_for_selector("[data-field]")

    _set_kind(page, "Radial")

    expect(_echo(page)).to_contain_text("radial-gradient")


def test_the_angle_row_belongs_to_linear_alone(page: Page, harness):
    """Angle is meaningless for solid and radial, so it is hidden — not
    redrawn, which would drop focus from the control that switched kind.
    """
    goto_ready(page, f"{harness}{_PATH}")
    page.wait_for_selector("[data-field]")

    angle = page.locator("[data-fill-angle-row]")
    expect(angle).not_to_be_visible()

    _set_kind(page, "Linear")
    expect(angle).to_be_visible()

    _set_kind(page, "Radial")
    expect(angle).not_to_be_visible()


def test_the_angle_still_writes_through_as_a_number(page: Page, harness):
    """Text input, integer model — the handler parses and clamps."""
    goto_ready(page, f"{harness}{_PATH}")
    page.wait_for_selector("[data-field]")
    _set_kind(page, "Linear")

    angle = page.locator("[data-fill-angle]").first
    angle.click()
    angle.fill("")
    page.keyboard.type("90")
    page.keyboard.press("Tab")

    expect(_echo(page)).to_contain_text("linear-gradient(90deg")
