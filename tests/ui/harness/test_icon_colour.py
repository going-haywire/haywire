"""An icon's glyph takes the icon's colour, also when the browser puts it in an inner span (#505).

In live check round 3 of #505 the haystack's warning triangle rendered white in Firefox: its
glyph sat in an inner ``<span>``, which the blanket ``.hw-panel *`` colour rule matched directly.
"""

from __future__ import annotations

import pytest
from playwright.sync_api import Page

from tests.ui.harness.nav import goto_ready

pytestmark = pytest.mark.ui


def test_a_glyph_in_an_inner_span_keeps_the_icons_colour(page: Page, harness) -> None:
    goto_ready(page, f"{harness}/icon-colour")
    colours = page.evaluate(
        """() => {
            const icon = document.querySelector('[data-testid="warning-icon"]');
            const span = document.createElement('span');
            span.setAttribute('aria-hidden', 'true');
            span.textContent = icon.textContent;
            icon.textContent = '';
            icon.appendChild(span);
            const body = getComputedStyle(icon.parentElement).color;
            return {icon: getComputedStyle(icon).color, span: getComputedStyle(span).color, body};
        }"""
    )

    assert colours["icon"] != colours["body"], (
        "the icon carries the warning colour, not the panel's text colour"
    )
    assert colours["span"] == colours["icon"]
