"""A pin's tooltip is drawn in the browser: hovering shows it without a server round trip."""

from __future__ import annotations

import pytest
from playwright.sync_api import Page

from haywire.ui import hover_tip
from tests.ui.harness.nav import goto_ready, wait_for_canvas_settled
from tests.ui.harness.test_edge_style_menu import _PATH, _STYLED

pytestmark = pytest.mark.ui


def _open(page: Page, harness) -> None:
    goto_ready(page, f"{harness}{_PATH}")
    page.wait_for_selector(_STYLED)
    wait_for_canvas_settled(page)
    install_hover_tips(page)


def install_hover_tips(page: Page) -> None:
    """Add the hover-tip script to a harness page; AppShell installs it on studio pages."""
    page.add_script_tag(content=hover_tip._SCRIPT.removeprefix("<script>").removesuffix("</script>"))
