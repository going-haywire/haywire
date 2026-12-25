"""``hui.menu_row``: one command in a menu, one CSS block for its look, and a click that closes the menu.

Drawn in a context menu's popup on a page, as a panel draws it (``tests/ui/menus/on_menu.py``). The
user clicks a row, as the browser reports it; the test reads the row's classes, style and text,
and whether the popup is still open.

The expected values come from the design guide: §8.8b (the row sets no look of its own; the
disabled row's look and its pointer events; the shortcut suffix, ``⌘C`` / ``Ctrl+C`` for Copy;
*Closing*), §2.8a (the menu-row tokens, each optional) and §8.23 (a shortcut is drawn in both
spellings); and from the docstrings of ``menu_row``, ``icon_action`` and ``menu_dismiss``.
"""

from __future__ import annotations

import re
from typing import Any

import pytest
from nicegui import ui

from haywire.core.signals import Copy
from haywire.ui import elements as hui
from haywire.ui.app.shell import STATIC_CSS
from haywire.ui.components.popup import Popup
from haywire.ui.themes.workbench import BaseTheme
from tests.ui.menus.on_menu import Menu, hover, in_popup, leaf, submenu_rows
from tests.ui.user_wait import eventually
from tests.ui.widget.on_page import click

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

#: The menu-row tokens of the design guide's table (§2.8a), each one a theme may set.
_TOKENS = (
    "--hw-menu-row-text",
    "--hw-menu-row-icon",
    "--hw-menu-row-icon-size",
    "--hw-menu-row-hover-bg",
    "--hw-menu-row-font-size",
    "--hw-menu-row-font-weight",
    "--hw-menu-row-text-transform",
)

#: A class that would put a colour, size or weight on the row itself: the look per call site the
#: element exists to abolish.
_LOOK_CLASS = re.compile(r"^(text-(xs|sm|base|lg)|font-|hw-text-|text-[a-z]+-\d{3}|uppercase)")


async def _one_row(user: Any, draw: Any) -> tuple[Menu, ui.element]:
    """Draw ``draw()``'s row in a popup; return the menu and the one ``hw-menu-row`` it drew."""
    menu = await in_popup(user, draw)
    (row,) = [el for el in menu.box.descendants() if "hw-menu-row" in el.classes]
    return menu, row


def _shortcut(row: ui.element) -> tuple[list[object], list[object]]:
    """The text of the row's macOS and other-platform shortcut spans."""
    mac = [getattr(el, "text", None) for el in row.descendants() if "hw-keys-mac" in el.classes]
    other = [getattr(el, "text", None) for el in row.descendants() if "hw-keys-other" in el.classes]
    return mac, other


def _block(selector: str) -> str:
    """The declarations of the shell stylesheet's rule for ``selector``."""
    match = re.search(re.escape(selector) + r"\s*\{([^}]*)\}", STATIC_CSS)
    assert match is not None, f"the shell's stylesheet has no {selector} rule"
    return match.group(1)


# =============================================================================
# The row marks itself and styles nothing
# =============================================================================


async def test_a_menu_row_carries_its_marker_and_no_look_of_its_own(user):
    _menu, row = await _one_row(user, lambda: hui.menu_row("Delete Node", icon="delete"))

    assert [c for c in row.classes if _LOOK_CLASS.match(c)] == []
    assert row.style == {}


async def test_a_menu_rows_icon_is_marked_for_the_icon_token(user):
    _menu, row = await _one_row(user, lambda: hui.menu_row("Delete Node", icon="delete"))

    assert len([el for el in row.descendants() if "hw-menu-row-icon" in el.classes]) == 1


async def test_a_submenu_row_is_a_menu_row_whose_chevron_follows_the_icon_token(user):
    """The row that expands and the rows beside it are one element, so styling one styles the other."""
    menu = await in_popup(user, lambda: hui.submenu_row("Rebuild", icon="refresh", enabled=False))
    (row,) = submenu_rows(menu.box)

    assert "hw-menu-row" in row.classes
    assert len([el for el in row.descendants() if "hw-menu-row-icon" in el.classes]) == 2


# =============================================================================
# A disabled row
# =============================================================================


async def test_a_disabled_row_greys_without_the_pointer_cursor(user):
    _menu, row = await _one_row(user, lambda: hui.menu_row("Delete", icon="delete", enabled=False))

    assert "hw-disabled" in row.classes
    assert row.style.get("opacity") == "0.4"
    assert row.style.get("cursor") == "default"  # `.hw-menu-row` sets `cursor: pointer`


async def test_a_click_on_a_disabled_row_runs_nothing(user):
    ran: list[str] = []
    menu, row = await _one_row(
        user, lambda: hui.menu_row("Delete", on_click=lambda: ran.append("delete"), enabled=False)
    )
    assert menu.popup is not None

    click(user, row)

    assert ran == []
    assert menu.popup.is_open is True


async def test_a_disabled_row_keeps_its_pointer_events_for_its_tooltip(user):
    """A greyed command is where "why can't I use this?" most needs an answer: ``pointer-events: none``
    would keep its tooltip from ever opening.
    """
    _menu, row = await _one_row(
        user, lambda: hui.menu_row("Detach", enabled=False, tooltip="Only a promoted pin can be detached")
    )
    assert "hw-disabled" in row.classes

    assert "pointer-events" not in row.style
    # `.tooltip()` draws its tooltip beside the row, aimed at it by its html id.
    tips = [
        el
        for el in user.client.elements.values()
        if isinstance(el, ui.tooltip) and el.props.get("target") == f"#{row.html_id}"
    ]
    assert len(tips) == 1
    assert tips[0].text


def test_the_hover_background_skips_a_disabled_row_by_selector_not_by_blinding_it():
    assert ".hw-menu-row:not(.hw-disabled):hover {" in STATIC_CSS
    assert "pointer-events" not in _block(".hw-menu-row.hw-disabled")


# =============================================================================
# A command's shortcut
# =============================================================================


@pytest.mark.parametrize("enabled", [True, False])
async def test_a_row_naming_a_command_shows_its_shortcut_in_both_spellings(user, enabled):
    """On a disabled row too: the shortcut still works where the command applies."""
    _menu, row = await _one_row(
        user, lambda: hui.menu_row("Copy", icon="content_copy", command=Copy, enabled=enabled)
    )

    assert _shortcut(row) == (["⌘C"], ["Ctrl+C"])


async def test_a_row_naming_no_command_shows_no_shortcut(user):
    _menu, row = await _one_row(user, lambda: hui.menu_row("Rename"))

    assert _shortcut(row) == ([], [])


# =============================================================================
# The one CSS block, and the theme that sets it
# =============================================================================


def test_the_menu_row_block_reads_a_token_for_each_of_its_looks():
    block = _block(".hw-menu-row")
    for prop in ("color", "font-size", "font-weight", "text-transform"):
        declaration = re.search(rf"(?<![-\w]){prop}:\s*([^;]+);", block)
        assert declaration is not None, f"{prop} is not set in the .hw-menu-row block"
        assert "--hw-menu-row-" in declaration.group(1), f"{prop} reads no menu-row token"


def test_every_menu_row_token_the_stylesheet_reads_is_one_of_the_design_guides():
    """A token the stylesheet reads that is not in the table is one no theme was told it may set."""
    read = set(re.findall(r"var\((--hw-menu-row-[a-z-]+)", STATIC_CSS))
    assert read, "the stylesheet reads no menu-row token"

    assert read <= set(_TOKENS)


def test_a_theme_sets_each_menu_row_token():
    """A theme's ``menu_row_*`` field is emitted as its ``--hw-menu-row-*`` token."""
    fields = {token.removeprefix("--hw-").replace("-", "_"): f"value-{n}" for n, token in enumerate(_TOKENS)}
    theme_cls = type("MenuTheme", (BaseTheme,), fields)

    emitted = theme_cls().to_css_vars()

    assert {token: emitted.get(token) for token in _TOKENS} == {
        token: f"value-{n}" for n, token in enumerate(_TOKENS)
    }


def test_a_menu_row_token_a_theme_leaves_unset_is_not_emitted():
    """So the ``.hw-menu-row`` block falls back to the semantic token beside it (§2.8a)."""
    emitted = BaseTheme().to_css_vars()

    assert [token for token in _TOKENS if token in emitted] == []


# =============================================================================
# A click closes the menu the row is drawn in (§8.8b, *Closing*)
# =============================================================================


async def test_a_command_row_runs_its_command_while_the_menu_is_open_then_closes_it(user):
    """The command first: closing the menu can clear gesture state the command still reads."""
    menus: list[Menu] = []
    open_when_run: list[bool] = []

    def copy() -> None:
        assert menus[0].popup is not None
        open_when_run.append(menus[0].popup.is_open)

    menu, row = await _one_row(user, lambda: hui.menu_row("Copy", on_click=copy))
    menus.append(menu)
    assert menu.popup is not None

    click(user, row)

    assert open_when_run == [True]
    assert menu.popup.is_open is False


async def test_a_row_that_does_not_close_leaves_the_menu_open(user):
    ran: list[str] = []
    menu, row = await _one_row(
        user, lambda: hui.menu_row("Collapse", on_click=lambda: ran.append("toggle"), closes=False)
    )
    assert menu.popup is not None

    click(user, row)

    assert ran == ["toggle"]
    assert menu.popup.is_open is True


async def test_a_row_in_a_nested_flyout_closes_the_whole_menu(user, ctx):
    ran: list[str] = []

    def draw() -> None:
        with hui.submenu_row("Detail"):
            leaf(ctx, draw=lambda: hui.menu_row("Full", on_click=lambda: ran.append("full")))

    menu = await in_popup(user, draw)
    assert menu.popup is not None
    (detail,) = submenu_rows(menu.box)
    flyout = await hover(user, detail)
    (full,) = [el for el in flyout.descendants() if "hw-menu-row" in el.classes]

    click(user, full)

    assert ran == ["full"]
    assert menu.popup.is_open is False


async def test_a_row_drawn_after_a_menu_closes_nothing(user):
    """The menu root ends with its box: a row drawn after the popup's content, outside it, has no
    menu to close.
    """
    ran: list[str] = []
    drawn: list[Any] = []

    @ui.page("/")
    def page() -> None:
        popup = Popup(position_x=0, position_y=0)
        with popup.content, hui.open_flyout_group(dismiss=popup.close):
            hui.menu_row("Inside")
        popup.open()
        drawn.extend([popup, hui.menu_row("Copy", on_click=lambda: ran.append("copy"))])

    await user.open("/")
    popup, row = drawn

    click(user, row)

    assert ran == ["copy"]
    assert popup.is_open is True


async def test_a_commands_coroutine_is_awaited_before_the_menu_closes(user):
    menus: list[Menu] = []
    open_when_done: list[bool] = []

    async def advance() -> None:
        assert menus[0].popup is not None
        open_when_done.append(menus[0].popup.is_open)

    menu = await in_popup(user, lambda: hui.icon_action("arrow_forward", on_click=advance))
    menus.append(menu)
    assert menu.popup is not None
    (button,) = [el for el in menu.box.descendants() if isinstance(el, ui.button)]

    click(user, button)
    await eventually(lambda: menu.popup is not None and not menu.popup.is_open)

    assert open_when_done == [True]
    assert menu.popup.is_open is False


@pytest.mark.parametrize(("closes", "still_open"), [(True, False), (False, True)])
async def test_an_icon_action_in_a_menu_is_a_command(user, closes, still_open):
    """It closes the menu after its click, unless told not to, as a menu row does."""
    ran: list[str] = []
    menu = await in_popup(
        user, lambda: hui.icon_action("content_paste", on_click=lambda: ran.append("paste"), closes=closes)
    )
    assert menu.popup is not None
    (button,) = [el for el in menu.box.descendants() if isinstance(el, ui.button)]

    click(user, button)

    assert ran == ["paste"]
    assert menu.popup.is_open is still_open


# =============================================================================
# hui.menu_dismiss, for a control that is not a row
# =============================================================================


async def test_a_dismiss_taken_while_drawing_closes_the_menu_from_a_later_click(user, ctx):
    """As ``CreateNodeMenuPanel`` does for its node list: it takes ``menu_dismiss()`` in ``draw()``
    and calls it once the user picked.
    """
    picked: list[str] = []

    def node_list() -> None:
        dismiss = hui.menu_dismiss()

        def pick() -> None:
            picked.append("node")
            dismiss()

        ui.button("pick", on_click=pick)

    menu = await in_popup(user, lambda: leaf(ctx, draw=node_list))
    assert menu.popup is not None
    (button,) = [el for el in menu.box.descendants() if isinstance(el, ui.button)]

    click(user, button)

    assert picked == ["node"]
    assert menu.popup.is_open is False


def test_a_dismiss_taken_outside_a_menu_does_nothing():
    """Outside a menu it is a function that does nothing, so a control drawn anywhere may call it."""
    hui.menu_dismiss()()
