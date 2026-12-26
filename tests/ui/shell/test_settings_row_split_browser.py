"""A settings row's label takes half the row, up to a maximum width, and its widget the rest.

A rule of the shell's stylesheet (``STATIC_CSS``), which every page of the studio carries; only a
browser lays it out (CS-V8). The test loads the stylesheet into a page of its own and measures rows
of the design guide's markup: a ``.sf-label`` and a ``.sf-widget`` side by side in a flex row.

The expected values come from the design guide, §4.5 *Compact-Fields System*: "a label that takes
half the row up to a maximum width (``--hw-max-label-width``, default 9rem) while the widget takes
the rest. So a row is split 50/50 until it is twice the maximum wide, then only the widget grows";
and its token table: ``--hw-max-label-width`` is "set on a row or any ancestor".
"""

from __future__ import annotations

import pytest
from playwright.sync_api import Page

from haywire.ui.app.shell import STATIC_CSS

pytestmark = pytest.mark.browser

_REM = 16  # the page's root font size, in px: a browser's default
# A width this close to the expected one is the browser's rounding, not another rule.
_SLACK = 0.5


def _row(row_id: str, width: int, ancestor_style: str = "") -> str:
    return (
        f'<div style="{ancestor_style}"><div id="{row_id}" style="display: flex; width: {width}px">'
        '<div class="sf-label">Label</div><div class="sf-widget">widget</div></div></div>'
    )


def _widths(page: Page, row_id: str) -> tuple[float, float]:
    """The label's and the widget's laid-out widths in the row ``row_id``, in px."""
    return tuple(
        page.evaluate(
            f"() => ['.sf-label', '.sf-widget'].map("
            f"s => document.querySelector('#{row_id} ' + s).getBoundingClientRect().width)"
        )
    )


@pytest.mark.parametrize(
    ("width", "ancestor_style", "label"),
    [
        (200, "", 100),
        (18 * _REM, "", 9 * _REM),
        (600, "", 9 * _REM),
        (600, "--hw-max-label-width: 5rem", 5 * _REM),
    ],
    ids=["narrow-half", "twice-the-maximum", "wide-capped", "an-ancestors-maximum"],
)
def test_the_label_takes_half_the_row_up_to_its_maximum_and_the_widget_the_rest(
    page: Page, width: int, ancestor_style: str, label: float
):
    page.set_content(
        f"<html><head><style>html {{ font-size: {_REM}px }} {STATIC_CSS}</style></head>"
        f"<body>{_row('row', width, ancestor_style)}</body></html>"
    )

    label_width, widget_width = _widths(page, "row")

    assert abs(label_width - label) <= _SLACK
    assert abs(widget_width - (width - label)) <= _SLACK
