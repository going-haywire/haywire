"""The matrix widget, driven through a real browser."""

from __future__ import annotations

import pytest
from playwright.sync_api import Page, expect

from tests.ui.harness.nav import goto_ready

_PATH = "/matrix-widget"

pytestmark = pytest.mark.ui


def _cell(page: Page, matrix: str, row: int, col: int):
    return page.locator(f'[data-matrix="{matrix}"] [data-matrix-cell="{row},{col}"]')


def test_editing_a_cell_writes_that_row_and_column(page: Page, harness: str) -> None:
    goto_ready(page, f"{harness}{_PATH}")
    cell = _cell(page, "m3", 1, 2)
    cell.locator(".number-drag__center").dblclick()
    field = cell.locator("input")
    field.fill("2.5")
    field.press("Enter")
    expect(page.locator('[data-testid="echo-m3"]')).to_have_text(
        "[[1.0, 0.0, 0.0], [0.0, 1.0, 2.5], [0.0, 0.0, 1.0]]"
    )
