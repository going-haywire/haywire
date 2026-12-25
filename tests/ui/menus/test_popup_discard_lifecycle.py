"""Render, then discard: a context menu whose tree draws no leaf leaves nothing on the page.

A context menu decides whether to open by drawing its whole tree into a popup nobody sees, and
keeps the popup only if a leaf panel drew (ADR 0029, *Routing*; ``BaseContextMenuProvider``'s
``_open_menu``). That rests on two promises: a popup built and not yet opened is not shown
(``Popup``'s ``start-visible``), and a discarded popup takes what its panels drew with it, a timer
one of them started included. Otherwise a right-click that shows nothing would leave an empty
popup behind, or a timer per discarded menu.

The menu is the account menu's provider, a real ``AccountMenuProvider`` over a real session,
opening a surface whose panels are a library of the test's own (``on_panels.write_panel_library``):
a hosting panel that starts a timer and hosts a surface with no panels, so nothing leafy draws.
"""

from __future__ import annotations

from typing import Any

import pytest
from nicegui import ui

from haywire.ui.app.account_menu import AccountMenuProvider
from haywire.ui.components.popup import Popup
from tests.ui.panel.on_form import draw_form
from tests.ui.panel.on_panels import LIBRARY_PRELUDE

pytestmark = [pytest.mark.anyio]

_NOTHING_LEAFY = (
    LIBRARY_PRELUDE
    + '''
from haywire.barn.builtin.surfaces import AccountMenuSurface


DRAWS = []


class Nothing(Surface):
    id = surface_id("nothing")


@panel(surface=AccountMenuSurface, hosts=(Nothing,), label="Layout")
class Layout(BasePanel):
    """A layout panel: it draws its arrangement, and a timer, whether or not a leaf lands in it."""

    def draw(self, ctx, layout):
        DRAWS.append(self)
        with layout:
            ui.timer(60.0, lambda: None)
            self.render_surface(Nothing, ctx)
'''
)


def _on_the_page(user: Any, kind: type) -> list[Any]:
    return [el for el in user.client.elements.values() if isinstance(el, kind)]


@pytest.mark.unit
async def test_a_popup_built_and_not_yet_opened_is_not_shown(user):
    """The component shows its card only once ``open()`` is called (``start-visible`` false)."""
    built: list[Popup] = []

    def draw() -> None:
        popup = Popup(position_x=10, position_y=20)
        with popup:
            ui.label("a panel drew this")
        built.append(popup)

    await draw_form(user, draw)
    (popup,) = built

    assert popup.props["start-visible"] is False
    assert popup.is_open is False


@pytest.mark.integration
async def test_a_menu_whose_tree_draws_no_leaf_leaves_nothing_on_the_page(user, ctx, studio, panel_library):
    lib = panel_library({"menu": _NOTHING_LEAFY})
    provider = AccountMenuProvider(context=ctx, session=studio.session, panel_registry=lib.registry)
    await draw_form(user, lambda: None)
    assert _on_the_page(user, ui.timer) == []

    with user.client:
        provider.open((10.0, 20.0))
    assert len(lib.module("menu").DRAWS) == 1, "the menu's tree was not drawn"

    assert _on_the_page(user, Popup) == []
    assert _on_the_page(user, ui.timer) == []
