"""The Properties editor's toolbar: a tab per root surface that declares a ``presentation``, by order.

Root-ness comes from the panel registry (a surface some panel sits on and no panel hosts); the
``presentation`` filter is the toolbar's own. Every other host names the surface it opens, so
only this one needs a filter at all (ADR-0029, *Presentation*; ``PropertiesEditor``'s docstring).

The Properties editor is the studio's, drawn in the context slot of a real session beside a graph
editor (``real_editor.open_with_inspector``). Its surfaces and panels are a library of the test's
own (two libraries), written under a temporary folder and scanned into the app's panel registry
once for the file (``conftest.panels_in_the_app``). A tab is told by its surface's icon; a panel's section by
its test id; what a panel drew by its mark (``on_panels.mark``).
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import pytest
from nicegui import ui
from nicegui.testing import User

from tests.graph_editor.real_editor import Inspector, Studio, open_with_inspector
from tests.ui.panel.on_panels import LIBRARY_PRELUDE, PanelLibrary, drawn
from tests.ui.properties_editor.conftest import panels_in_the_app

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_LOW, _HIGH, _HOSTED = "hw_test_low_tab", "hw_test_high_tab", "hw_test_hosted_tab"

_HIGH_LIBRARY = (
    LIBRARY_PRELUDE
    + f"""
from haywire.ui.surface import Presentation


class HighTab(Surface):
    id = surface_id("high")
    order = 90
    presentation = Presentation(label="High", icon="{_HIGH}")


class HostedTab(Surface):
    \"\"\"Declares a presentation, but a panel hosts it, so that panel draws it, not the toolbar.\"\"\"

    id = surface_id("hosted")
    order = 15
    presentation = Presentation(label="Hosted", icon="{_HOSTED}")


@panel(surface=HighTab, hosts=(HostedTab,), label="High Panel", requires=AccessTier.VIEW)
class HighPanel(BasePanel):
    def draw(self, ctx, layout):
        with layout:
            mark("high")
            self.render_surface(HostedTab, ctx)


@panel(surface=HostedTab, label="Hosted Panel", requires=AccessTier.VIEW)
class HostedPanel(BasePanel):
    def draw(self, ctx, layout):
        with layout:
            mark("hosted")
"""
)

_LOW_LIBRARY = (
    LIBRARY_PRELUDE
    + f"""
from haywire.ui.surface import Presentation


class LowTab(Surface):
    id = surface_id("low")
    order = 10
    presentation = Presentation(label="Low", icon="{_LOW}")


class MenuSurface(Surface):
    \"\"\"A root surface with no chrome of its own: a menu, not a tab.\"\"\"

    id = surface_id("menu")
    order = 20


@panel(surface=LowTab, label="Low Panel", requires=AccessTier.VIEW)
class LowPanel(BasePanel):
    def draw(self, ctx, layout):
        with layout:
            mark("low")


@panel(surface=MenuSurface, label="Menu Panel", requires=AccessTier.VIEW)
class MenuPanel(BasePanel):
    def draw(self, ctx, layout):
        with layout:
            mark("menu")
"""
)


@dataclass
class _Libraries:
    high: PanelLibrary
    low: PanelLibrary


@pytest.fixture(scope="module")
def lib(library_system: Any, tmp_path_factory: pytest.TempPathFactory) -> Iterator[_Libraries]:
    """The test's surfaces and panels, in the app's panel registry for the file.

    Two libraries, the high tab's scanned first, so the registry holds it before the low tab and
    the order the toolbar shows is its own.
    """
    with (
        panels_in_the_app(library_system, tmp_path_factory, {"high": _HIGH_LIBRARY}) as high,
        panels_in_the_app(library_system, tmp_path_factory, {"low": _LOW_LIBRARY}) as low,
    ):
        yield _Libraries(high=high, low=low)


def _tabs(inspector: Inspector) -> list[str]:
    """The icons of the toolbar's tabs and of any other button the editor shows, top to bottom."""
    return [str(el.props["icon"]) for el in inspector.panel.descendants() if isinstance(el, ui.button)]


async def _open(user: User, studio: Studio) -> Inspector:
    _opened, inspector = await open_with_inspector(user, studio)
    return inspector


async def test_a_librarys_surface_is_a_tab_that_shows_its_panels(lib, user: User, studio: Studio) -> None:
    """The toolbar is discovered from the registry: a library adds a tab without naming it anywhere.

    The registry also holds the studio's menu surfaces, which declare no presentation: the
    toolbar draws at all only because it leaves them out.
    """
    inspector = await _open(user, studio)

    await inspector.show(user, _LOW)

    section = inspector.section(lib.low.panel("low", "LowPanel"))
    assert section is not None
    assert drawn(section) == ["low"]


async def test_the_tabs_are_sorted_by_their_surfaces_order(lib, user: User, studio: Studio) -> None:
    inspector = await _open(user, studio)

    ours = [icon for icon in _tabs(inspector) if icon in (_LOW, _HIGH)]

    assert ours == [_LOW, _HIGH]


async def test_a_hosted_surface_is_no_tab_its_host_panel_draws_it(lib, user: User, studio: Studio) -> None:
    """A surface some panel hosts is drawn by that panel, under its host's tab, even with a presentation."""
    inspector = await _open(user, studio)

    assert _HIGH in _tabs(inspector)
    assert _HOSTED not in _tabs(inspector)
    await inspector.show(user, _HIGH)
    section = inspector.section(lib.high.panel("high", "HighPanel"))
    assert section is not None
    assert drawn(section) == ["high", "hosted"]


async def test_a_menu_surface_draws_on_no_tab(lib, user: User, studio: Studio) -> None:
    """A root surface without a presentation is a menu: its panels show under none of the tabs."""
    inspector = await _open(user, studio)

    for icon in (_LOW, _HIGH):
        await inspector.show(user, icon)
        assert drawn(inspector.panel), f"the {icon} tab drew nothing"
        assert "menu" not in drawn(inspector.panel)


def test_no_menu_surface_of_the_studio_declares_presentation():
    """The test's surfaces prove the filter's *mechanism*; this proves the *catalog* obeys it.

    Every in-tree menu, toolbar or region surface (as opposed to a properties tab) declares no
    ``presentation``, so none of them could ever slip into the toolbar even if some future panel
    forgot to nest it under a host.
    """
    from haybale_graph_editor.surfaces import (
        EdgeMenu,
        GraphContext,
        GraphContextBody,
        GraphMoreActions,
        GraphToolBar,
        PinMenu,
        SelectionMenu,
        SelectionRebuildMenu,
        SelectionToolbar,
    )
    from haywire.barn.builtin.surfaces import AccountMenuSurface

    menu_surfaces = [
        GraphContext,
        GraphToolBar,
        GraphContextBody,
        GraphMoreActions,
        EdgeMenu,
        SelectionMenu,
        SelectionRebuildMenu,
        PinMenu,
        SelectionToolbar,
        AccountMenuSurface,
    ]
    for surface in menu_surfaces:
        assert surface.presentation is None, f"{surface.id!r} is a menu surface but declares presentation"
