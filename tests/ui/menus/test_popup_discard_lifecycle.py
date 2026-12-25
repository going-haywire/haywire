"""A context menu's popup: built hidden, kept only if its tree drew, and gone once the menu is dismissed.

A context menu decides whether to open by drawing its whole tree into a popup nobody sees, and
keeps the popup only if a leaf panel drew (ADR 0029, *Routing*; ``BaseContextMenuProvider``'s
``_open_menu``). That rests on two promises: a popup built and not yet opened is not shown
(``Popup``'s ``start-visible``), and a discarded popup takes what its panels drew with it, a timer
one of them started included. Otherwise a right-click that shows nothing would leave an empty
popup behind, or a timer per discarded menu.

A submenu row is a container, not a leaf, but one whose body drew is content: a menu holding only
such a row opens (``SubmenuRow``, #675). A menu that opened is deleted once it is dismissed, by a
command or a click beside it, and only after the command that closed it has finished (#658):
otherwise each right-click would leave one more popup on the page.

The menu is the account menu's provider, a real ``AccountMenuProvider`` over a real session,
opening a surface whose panels are a library of the test's own (``on_panels.write_panel_library``).
"""

from __future__ import annotations

from typing import Any

import pytest
from nicegui import ui

from haywire.ui.app.account_menu import AccountMenuProvider
from haywire.ui.components.popup import Popup
from tests.ui.menus.on_menu import SUBMENU_ROW_CLASS
from tests.ui.panel.on_form import draw_form
from tests.ui.panel.on_panels import LIBRARY_PRELUDE
from tests.ui.user_wait import eventually
from tests.ui.widget.on_page import click, send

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


_A_SUBMENU_ROW_OF_ONE_COMMAND = (
    LIBRARY_PRELUDE
    + '''
from haywire.barn.builtin.surfaces import AccountMenuSurface


class More(Surface):
    id = surface_id("more")


@panel(surface=AccountMenuSurface, hosts=(More,), label="More")
class MoreRow(BasePanel):
    """A hosting panel: a submenu row, its body the surface ``More``."""

    def draw(self, ctx, layout):
        with layout:
            with hui.submenu_row("More"):
                self.render_surface(More, ctx)


@panel(surface=More, label="Command")
class Command(BasePanel):
    """The one leaf of the menu, inside the row's body."""

    def draw(self, ctx, layout):
        with layout:
            hui.menu_row("Do it", on_click=lambda: None)
'''
)


_ONE_COMMAND = (
    LIBRARY_PRELUDE
    + '''
from haywire.barn.builtin.surfaces import AccountMenuSurface


FINISHED = []


@panel(surface=AccountMenuSurface, label="Command")
class Command(BasePanel):
    """A command that closes its menu first, through the provider, then goes on: a notice, a record.

    As the graph canvas's Search Nodes row closes its menu before it opens the search. The row is
    drawn in a column of its own, as a panel lays out its rows.
    """

    def draw(self, ctx, layout):
        def run():
            self.actions.close_open_menu()
            ui.notify("done")  # resolves the client through the row's slot, the column's
            FINISHED.append(True)

        with layout, ui.column():
            hui.menu_row("Do it", on_click=run, closes=False)
'''
)


def _on_the_page(user: Any, kind: type) -> list[Any]:
    return [el for el in user.client.elements.values() if isinstance(el, kind)]


def _open_menus(user: Any) -> list[Popup]:
    return [popup for popup in _on_the_page(user, Popup) if popup.is_open]


def _commands(popup: Popup) -> list[ui.element]:
    """The command rows in ``popup``: its menu rows, less the submenu rows that only expand."""
    return [
        el
        for el in popup.descendants()
        if "hw-menu-row" in el.classes and SUBMENU_ROW_CLASS not in el.classes
    ]


async def _account_menu(
    user: Any, ctx: Any, studio: Any, panel_library: Any, source: str
) -> tuple[AccountMenuProvider, Any]:
    """Open a page; return an account menu provider over the panel library ``source``, and its module."""
    lib = panel_library({"menu": source})
    provider = AccountMenuProvider(context=ctx, session=studio.session, panel_registry=lib.registry)
    await draw_form(user, lambda: None)
    return provider, lib.module("menu")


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


@pytest.mark.integration
async def test_a_menu_whose_only_content_is_a_submenu_row_with_a_command_opens(
    user, ctx, studio, panel_library
):
    """#675: the row's body drew a leaf, so the menu has content although its top level drew none."""
    provider, _ = await _account_menu(user, ctx, studio, panel_library, _A_SUBMENU_ROW_OF_ONE_COMMAND)

    with user.client:
        provider.open((10.0, 20.0))

    (menu,) = _open_menus(user)
    assert _commands(menu), "the open menu holds no command"


@pytest.mark.integration
@pytest.mark.parametrize("dismissal", ["a command", "a click beside it"])
async def test_a_menu_opened_and_dismissed_again_and_again_leaves_no_popup_on_the_page(
    user, ctx, studio, panel_library, dismissal
):
    """#658: each right-click built a popup and its dismissal only hid it, so the page kept growing."""
    provider, _ = await _account_menu(user, ctx, studio, panel_library, _A_SUBMENU_ROW_OF_ONE_COMMAND)

    for _ in range(3):
        with user.client:
            provider.open((10.0, 20.0))
        (menu,) = _open_menus(user)
        if dismissal == "a command":
            (command,) = _commands(menu)
            click(user, command)
        else:
            send(user, menu, "popup-close")  # the browser closes it on a click beside it
        assert not menu.is_open, "the menu did not close"

    await eventually(lambda: _on_the_page(user, Popup) == [])
    assert _on_the_page(user, Popup) == []


@pytest.mark.integration
async def test_a_command_that_closes_its_menu_and_goes_on_finishes_before_the_menu_goes(
    user, ctx, studio, panel_library
):
    """#658: deleting the popup at once would delete the row's column under the running command,
    and its next call through the row's slot (here a notice) would raise
    (``.insights/feedback_nicegui_async.md``, section 2).
    """
    provider, library = await _account_menu(user, ctx, studio, panel_library, _ONE_COMMAND)
    with user.client:
        provider.open((10.0, 20.0))
    (menu,) = _open_menus(user)
    (command,) = _commands(menu)

    click(user, command)

    await eventually(lambda: _on_the_page(user, Popup) == [])
    assert library.FINISHED == [True], "the command did not finish"
    assert _on_the_page(user, Popup) == [], "the closed menu stayed on the page"
