"""``hui.dropdown``: an icon that opens a panel above or below it, on click, and never auto-closes.

Drawn on a toolbar or in a context menu's popup, on a page, as a host draws it, with panels for
content (``tests/ui/menus/on_menu.py``). The user clicks the icon, as the browser reports Quasar's
opening of the menu, and clicks a control inside; the test reads the menu's placement, whether
it shows open, and what a control's click closed.

The expected values come from the design guide: §8.8c (the flyout and dropdown table, the
placement tables of ``align`` and ``direction``, the menu frame, the lift of nested popups, and
"never give a dropdown ``auto-close``"), §8.8b (*Closing*: which containers close and which defer
to the menu around them) and §2.9 (the overlay ladder); and from the docstrings of
``DropdownIcon``, ``SubmenuRow`` and ``_lift_nested_popups``. A Quasar point is "vertical
horizontal", the vertical word naming the edge, the horizontal ``start``, ``middle`` or ``end``.

What only a browser shows stays in the browser tier: that a lifted select's options open in
front of the flyout that holds them (``tests/ui/harness/test_edge_style_menu.py``) and that Quasar
flips a panel that would leave the viewport, which the design guide says no test may rely on.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from nicegui import ui

from haywire.ui import elements as hui
from tests.ui.menus.on_menu import (
    flyout_of,
    greyed,
    hover,
    icon_anchor,
    in_popup,
    leaf,
    on_toolbar,
    open_by_click,
    stacking,
)
from tests.ui.widget.on_page import click

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


def _placement(menu: ui.element) -> tuple[str, str]:
    """The Quasar ``anchor`` and ``self`` points a menu is placed by."""
    return str(menu.props.get("anchor")), str(menu.props.get("self"))


def _rows_in(box: ui.element) -> list[ui.element]:
    return [
        el for el in box.descendants() if "hw-menu-row" in el.classes and "hw-flyout-row" not in el.classes
    ]


# =============================================================================
# Placement
# =============================================================================


async def test_a_dropdown_asked_nothing_hangs_below_its_icon_at_the_left(user, ctx):
    """The default, ``align="left"`` and ``direction="down"``: its top edge on the icon's bottom, left
    edges together, so it grows rightward.
    """

    def draw() -> None:
        with hui.dropdown("tune", tooltip="Appearance"):
            leaf(ctx)

    toolbar = await on_toolbar(user, draw)

    assert _placement(flyout_of(icon_anchor(toolbar.box, "tune"))) == ("bottom start", "top start")


@pytest.mark.parametrize(
    ("align", "direction", "points"),
    [
        ("left", "down", ("bottom start", "top start")),
        ("right", "down", ("bottom end", "top end")),
        ("center", "down", ("bottom middle", "top middle")),
        ("left", "up", ("top start", "bottom start")),
        ("right", "up", ("top end", "bottom end")),
        ("center", "up", ("top middle", "bottom middle")),
    ],
)
async def test_align_and_direction_place_the_panel(user, ctx, align, direction, points):
    """``direction="up"`` stands the panel above: its bottom edge meets the icon's top."""

    def draw() -> None:
        with hui.dropdown("tune", align=align, direction=direction):
            leaf(ctx)

    toolbar = await on_toolbar(user, draw)

    assert _placement(flyout_of(icon_anchor(toolbar.box, "tune"))) == points


@pytest.mark.parametrize(
    ("kwargs", "named"), [({"align": "middle"}, "middle"), ({"direction": "sideways"}, "sideways")]
)
def test_an_unknown_placement_is_refused_where_it_is_written(kwargs, named):
    """An author's typo is an error at construction, not a panel that opens somewhere surprising."""
    with pytest.raises(ValueError, match=named):
        hui.dropdown("tune", **kwargs)


@pytest.mark.parametrize("closes", [False, True], ids=["fields", "commands"])
async def test_a_dropdown_never_auto_closes(user, ctx, closes):
    """Quasar's ``auto-close`` shuts a menu on any click inside it, so the first click into a field
    would close the panel. A dropdown of commands has none either: its commands close it instead.
    """

    def draw() -> None:
        with hui.dropdown("tune", closes=closes):
            leaf(ctx)

    toolbar = await on_toolbar(user, draw)

    assert "auto-close" not in flyout_of(icon_anchor(toolbar.box, "tune")).props


@pytest.mark.parametrize(
    ("closes", "auto_closes"), [(True, True), (False, False)], ids=["commands", "fields"]
)
async def test_a_submenu_row_auto_closes_only_when_it_holds_commands(user, ctx, closes, auto_closes):
    """``hui.submenu_row(closes=False)`` is a panel of fields, as a default dropdown is: "there is no
    ``auto-close``, so a click into a field does not dismiss the flyout" (its docstring).
    """

    def draw() -> None:
        with hui.submenu_row("Style", closes=closes):
            leaf(ctx)

    menu = await in_popup(user, draw)
    (row,) = [el for el in menu.box.descendants() if "hw-flyout-row" in el.classes]

    assert ("auto-close" in flyout_of(row).props) is auto_closes


async def test_a_flyout_opens_beside_its_icon_and_auto_closes(user, ctx):
    """The command flyout keeps the other column of the table: beside the anchor, ``auto-close`` on."""

    def draw() -> None:
        with hui.flyout("more_horiz"):
            leaf(ctx)

    toolbar = await on_toolbar(user, draw)
    menu = flyout_of(icon_anchor(toolbar.box, "more_horiz"))

    assert _placement(menu) == ("top end", "top start")
    assert "auto-close" in menu.props


async def test_a_dropdown_wears_the_menu_frame(user, ctx):
    """The same rows look the same in a dropdown as in a context menu's popup."""
    from haywire.ui.app.shell import STATIC_CSS

    def draw() -> None:
        with hui.dropdown("tune"):
            leaf(ctx)

    toolbar = await on_toolbar(user, draw)

    assert "hw-menu-card" in flyout_of(icon_anchor(toolbar.box, "tune")).classes
    assert ".q-menu.hw-menu-card {" in STATIC_CSS


# =============================================================================
# One open path, and an empty body
# =============================================================================


def _flyout_and_dropdown(ctx: Any) -> None:
    with hui.flyout("more_horiz"):
        leaf(ctx, "command")
    with hui.dropdown("tune"):
        leaf(ctx, "field")


async def test_opening_a_dropdown_closes_the_open_flyout_beside_it(user, ctx):
    toolbar = await on_toolbar(user, lambda: _flyout_and_dropdown(ctx))
    flyout = await hover(user, icon_anchor(toolbar.box, "more_horiz"))

    open_by_click(user, icon_anchor(toolbar.box, "tune"))

    assert flyout.value is False


async def test_opening_a_flyout_closes_the_open_dropdown_beside_it(user, ctx):
    toolbar = await on_toolbar(user, lambda: _flyout_and_dropdown(ctx))
    dropdown = open_by_click(user, icon_anchor(toolbar.box, "tune"))
    assert dropdown.value is True

    await hover(user, icon_anchor(toolbar.box, "more_horiz"))

    assert dropdown.value is False


async def test_a_dropdown_whose_body_drew_nothing_is_greyed(user):
    def draw() -> None:
        with hui.dropdown("tune"):
            pass

    toolbar = await on_toolbar(user, draw)

    assert greyed(icon_anchor(toolbar.box, "tune"))


# =============================================================================
# Popups opened inside: lifted above a panel of fields, left alone in a menu of commands
# =============================================================================


def _the_body(kind: str) -> Any:
    """Open the body of ``kind``, for ``content`` to draw into."""
    if kind == "dropdown":
        return hui.dropdown("tune")
    if kind == "fields row":
        return hui.submenu_row("Style", closes=False)
    if kind == "flyout":
        return hui.flyout("tune")
    return hui.submenu_row("Edit")


def _stacking_of(element: ui.element) -> int | None:
    """The z-index ``element``'s own popup is given: a select's option list, or the menu itself."""
    if isinstance(element, ui.select):
        style = element.props.get("popup-content-style")
        return stacking(style) if style else None
    return stacking(element.style["z-index"]) if "z-index" in element.style else None


_POPUPS: dict[str, Callable[[], ui.element]] = {
    "select": lambda: ui.select(["a", "b"]),
    "menu": ui.menu,
    "context menu": ui.context_menu,
}


@pytest.mark.parametrize("kind", ["dropdown", "fields row"])
@pytest.mark.parametrize("popup", list(_POPUPS))
async def test_a_popup_opened_inside_a_panel_of_fields_opens_above_it(user, ctx, kind, popup):
    """A select's option list, a colour picker or a row's menu is a Quasar portal of its own at the
    interaction tier, behind the panel one rung above it. It teleports to ``<body>``, so the panel
    stamps the lift on its whole body, content a widget factory built included.

    ``ui.context_menu`` is no ``ui.menu``: a row's right-click menu once opened behind its panel.
    """
    built: list[ui.element] = []

    def draw() -> None:
        with _the_body(kind):
            leaf(ctx, draw=lambda: built.append(_POPUPS[popup]()))

    menu = await in_popup(user, draw)
    (inner,) = built
    holder = [el for el in menu.box.descendants() if isinstance(el, hui.FlyoutMenu)][0]

    lifted = _stacking_of(inner)
    assert lifted is not None, "the popup inside was not lifted"
    assert lifted > stacking(holder.style["z-index"])


@pytest.mark.parametrize("kind", ["flyout", "command row"])
async def test_a_menu_of_commands_leaves_a_popup_inside_it_alone(user, ctx, kind):
    """Lifting there would let a panel's own select escape above overlays it belongs under (§2.9)."""
    built: list[ui.element] = []

    def draw() -> None:
        with _the_body(kind):
            leaf(ctx, draw=lambda: built.append(ui.select(["a", "b"])))

    await in_popup(user, draw)
    (select,) = built

    assert "popup-content-style" not in select.props


# =============================================================================
# What a click inside closes (§8.8b, *Closing*)
# =============================================================================


def _command_row(ran: list[str], name: str, **kwargs: Any) -> None:
    hui.menu_row(name, on_click=lambda: ran.append(name), **kwargs)


async def test_a_command_in_a_dropdown_of_commands_on_a_toolbar_closes_the_dropdown(user, ctx):
    """With no menu around it, the dropdown is the menu root."""
    ran: list[str] = []

    def draw() -> None:
        with hui.dropdown("more_horiz", closes=True):
            leaf(ctx, draw=lambda: _command_row(ran, "copy"))

    toolbar = await on_toolbar(user, draw)
    dropdown = open_by_click(user, icon_anchor(toolbar.box, "more_horiz"))

    click(user, _rows_in(dropdown)[0])

    assert ran == ["copy"]
    assert dropdown.value is False


async def test_a_command_in_a_dropdown_of_commands_in_a_menu_closes_the_whole_menu(user, ctx):
    ran: list[str] = []

    def draw() -> None:
        with hui.dropdown("more_horiz", closes=True):
            leaf(ctx, draw=lambda: _command_row(ran, "reset"))

    menu = await in_popup(user, draw)
    assert menu.popup is not None
    dropdown = open_by_click(user, icon_anchor(menu.box, "more_horiz"))

    click(user, _rows_in(dropdown)[0])

    assert ran == ["reset"]
    assert menu.popup.is_open is False


async def test_a_button_in_a_dropdown_of_fields_closes_nothing(user, ctx):
    """Nothing inside a panel closes it, a button beside the fields included, whatever it says."""
    ran: list[str] = []

    def draw() -> None:
        with hui.dropdown("tune"):
            leaf(ctx, draw=lambda: hui.icon_action("refresh", on_click=lambda: ran.append("refresh")))

    menu = await in_popup(user, draw)
    assert menu.popup is not None
    dropdown = open_by_click(user, icon_anchor(menu.box, "tune"))

    click(user, icon_anchor(dropdown, "refresh"))

    assert ran == ["refresh"]
    assert dropdown.value is True
    assert menu.popup.is_open is True


async def test_a_command_in_a_row_of_fields_closes_nothing(user, ctx):
    """``hui.submenu_row(closes=False)`` is a panel, as a default dropdown is."""
    ran: list[str] = []

    def draw() -> None:
        with hui.submenu_row("Style", closes=False):
            leaf(ctx, draw=lambda: _command_row(ran, "swap"))

    menu = await in_popup(user, draw)
    assert menu.popup is not None
    (row,) = [el for el in menu.box.descendants() if "hw-flyout-row" in el.classes]
    flyout = await hover(user, row)

    click(user, _rows_in(flyout)[0])

    assert ran == ["swap"]
    assert flyout.value is True
    assert menu.popup.is_open is True
