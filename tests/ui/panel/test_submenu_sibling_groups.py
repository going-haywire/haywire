"""Opening one submenu row closes the other, when the rows are panels that never heard of each other.

The sibling group belongs to the box the rows are drawn in (a popup, or a hosting panel's
``render_surface``), never to the panel that draws a row: ``open_flyout_group``'s docstring and
ADR 0029. A group per panel, or per surface, is the bug a naive change brings back, and only
panels that are blind to each other catch it. ``tests/ui/test_flyout_nesting.py`` checks the
same of the bare ``hui.submenu_row``.

The panels are real ``@panel`` classes in a library's folder, scanned by
``PanelRegistry.add_folder``, and drawn in one popup's group as a context menu draws them, for a
real session's context. A row opens on the browser's ``mouseenter`` after a short delay
(``FLYOUT_OPEN_DELAY_S``), so a test waits until the menu shows open.
"""

from __future__ import annotations

from typing import Any

import pytest
from nicegui import ui

from haywire.ui.elements.flyout import FlyoutMenu, open_flyout_group
from haywire.ui.panel.host_rendering import render_panel
from haywire.ui.panel.layout import PanelLayout
from tests.ui.panel.on_form import Form, draw_form
from tests.ui.panel.on_panels import LIBRARY_PRELUDE, PanelLibrary
from tests.ui.user_wait import eventually
from tests.ui.widget.on_page import send

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


def _row(name: str) -> str:
    """A panel class ``name`` that draws one submenu row of its own, on surface ``{surface}``."""
    return f'''
@panel(surface={{surface}}, label="{name}", order={{order}})
class {name}(BasePanel):
    def draw(self, ctx, layout):
        with layout:
            with hui.submenu_row("{name}"):
                ui.label("{name} content")
'''


_ONE_SURFACE = (
    LIBRARY_PRELUDE
    + """
class Menu(Surface):
    id = surface_id("menu")
"""
    + _row("RowA").format(surface="Menu", order=10)
    + _row("RowB").format(surface="Menu", order=20)
)

_TWO_SURFACES = (
    LIBRARY_PRELUDE
    + '''
class Root(Surface):
    id = surface_id("root")


class RegionOne(Surface):
    id = surface_id("region_one")


class RegionTwo(Surface):
    id = surface_id("region_two")


@panel(surface=Root, hosts=(RegionOne, RegionTwo), label="RootLayout")
class RootLayout(BasePanel):
    """Draws two regions into one popup, as the graph's context menu draws its toolbar and body."""

    def draw(self, ctx, layout):
        with layout:
            self.render_surface(RegionOne, ctx)
            self.render_surface(RegionTwo, ctx)
'''
    + _row("RowA").format(surface="RegionOne", order=100)
    + _row("RowB").format(surface="RegionTwo", order=100)
)


async def _popup(user: Any, ctx: Any, lib: PanelLibrary, surface: type) -> Form:
    """Draw ``surface``'s panels in one popup's sibling group, as a context menu draws its box."""

    def draw() -> None:
        with open_flyout_group():
            layout = PanelLayout(ui.column())
            for cls in lib.registry.get_panels(surface):
                render_panel(cls, ctx, layout, registry=lib.registry)

    return await draw_form(user, draw)


def _rows(form: Form) -> list[tuple[ui.element, FlyoutMenu]]:
    """Each submenu row the form drew, with the flyout it opens, in page order."""
    rows = [el for el in form.box.descendants() if "hw-flyout-row" in el.classes]
    return [(row, next(el for el in row.descendants() if isinstance(el, FlyoutMenu))) for row in rows]


async def _hover(user: Any, row: ui.element, menu: FlyoutMenu) -> None:
    """Move the pointer onto ``row``, and wait until its flyout shows open."""
    send(user, row, "mouseenter")
    await eventually(lambda: menu.value is True)
    assert menu.value is True, "the row's flyout did not open on hover"


@pytest.mark.parametrize(
    ("source", "surface"),
    [(_ONE_SURFACE, "Menu"), (_TWO_SURFACES, "Root")],
    ids=["two panels on one surface", "two surfaces in one popup"],
)
async def test_opening_one_panels_row_closes_the_other_panels_row(user, ctx, panel_library, source, surface):
    lib = panel_library({"panels": source})
    form = await _popup(user, ctx, lib, getattr(lib.module("panels"), surface))
    (row_a, menu_a), (row_b, menu_b) = _rows(form)

    await _hover(user, row_a, menu_a)
    await _hover(user, row_b, menu_b)

    assert menu_a.value is False
