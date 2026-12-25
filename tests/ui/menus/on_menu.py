"""Menus drawn on a page under NiceGUI's user simulation, and what a user does to them (CS-V2, CS-V3).

A menu is drawn from ``hui``'s own elements, inside the box a host opens: a context menu's
``Popup``, its content the menu root (``in_popup``), or a toolbar, which closes nothing
(``on_toolbar``). Its content is panels, drawn through ``render_panel`` as a host draws a
surface's panels (``leaf``): the design guide's §8.8c, "a body must still be built from panels",
since the emptiness rule counts what ``render_panel`` drew. A panel's draw is gated on the
principal's tier, which ``render_panel`` reads from the session's context (``ctx``).

A test acts as the browser does, through ``tests/ui/widget/on_page.py``: the pointer entering or
leaving a row (``mouseenter``, ``mouseleave``), a click, and the ``update:model-value`` a Quasar
menu sends when its anchor's click opens it (``open_by_click``). It reads back what the page
holds: an element's ``props``, ``classes``, ``style`` and ``text``, and a menu's ``value`` (open or
not). The anchors are found by the marker classes ``hui`` gives them, never by their wording.

    async def test_x(user, ctx):
        menu = await in_popup(user, lambda: draw_row_with_a_leaf(ctx))
        (row,) = submenu_rows(menu.box)
        await hover(user, row)
        assert flyout_of(row).value is True
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from nicegui import ui
from nicegui.testing import User

from haywire.ui import elements as hui
from haywire.ui.components.popup import Popup
from haywire.ui.elements.flyout import FlyoutMenu
from haywire.ui.panel.host_rendering import render_panel
from haywire.ui.panel.layout import PanelLayout
from tests.ui.panel.on_panels import probe_panel
from tests.ui.user_wait import eventually
from tests.ui.widget.on_page import send

#: The class ``hui.submenu_row`` gives the row that expands (``flyout._anchor_row``).
SUBMENU_ROW_CLASS = "hw-flyout-row"


@dataclass
class Menu:
    """A menu drawn on the user's page: the element its content is drawn in, and its popup if any."""

    user: User
    box: ui.element
    popup: Popup | None = None


async def in_popup(user: User, draw: Callable[[], object]) -> Menu:
    """Open a page with a context menu's popup on it, ``draw`` drawing its content; return the menu.

    The popup is the menu root, as ``BaseContextMenuProvider._open_menu`` makes it: its content is
    drawn in ``hui.open_flyout_group(dismiss=popup.close)``, and the popup is open.
    """
    menus: list[Menu] = []

    @ui.page("/")
    def page() -> None:
        popup = Popup(position_x=0, position_y=0, backdrop_click_close=True)
        with popup.content, hui.open_flyout_group(dismiss=popup.close):
            draw()
        popup.open()
        menus.append(Menu(user=user, box=popup.content, popup=popup))

    await user.open("/")
    (menu,) = menus
    return menu


async def on_toolbar(user: User, draw: Callable[[], object]) -> Menu:
    """Open a page with a toolbar on it, ``draw`` drawing its content; return it.

    A toolbar is a menu level with no root: ``hui.open_flyout_group()`` with nothing to dismiss,
    so a ``hui.flyout`` or ``hui.dropdown`` on it is the root of its own menu.
    """
    menus: list[Menu] = []

    @ui.page("/")
    def page() -> None:
        with ui.row() as box, hui.open_flyout_group():
            draw()
        menus.append(Menu(user=user, box=box))

    await user.open("/")
    (menu,) = menus
    return menu


def leaf(ctx: Any, name: str = "leaf", *, draw: Callable[[], object] | None = None) -> None:
    """Draw a leaf panel here, through ``render_panel``, as a host draws a surface's panel.

    The panel marks ``name`` (``on_panels.mark``, read back with ``on_panels.drawn``); ``draw``, when
    given, runs inside its ``draw()``, in the menu level the panel is drawn in, as a panel draws a
    ``hui.menu_row`` there.
    """

    def on_draw(_panel: Any, _ctx: Any) -> None:
        if draw is not None:
            draw()

    drawn_here = render_panel(probe_panel(name, on_draw=on_draw), ctx, PanelLayout(ui.column()))
    assert drawn_here, f"the leaf panel {name!r} did not draw"


# =============================================================================
# The anchors and their menus
# =============================================================================


def submenu_rows(box: ui.element) -> list[ui.element]:
    """The anchor rows of the ``hui.submenu_row``s drawn inside ``box``, in page order."""
    return [el for el in box.descendants() if SUBMENU_ROW_CLASS in el.classes]


def icon_anchor(box: ui.element, icon: str) -> ui.button:
    """The one icon button inside ``box`` that shows ``icon`` (a ``hui.flyout`` or ``hui.dropdown``)."""
    (found,) = [el for el in box.descendants() if isinstance(el, ui.button) and el.props.get("icon") == icon]
    return found


def flyout_of(anchor: ui.element) -> FlyoutMenu:
    """The menu ``anchor`` opens: the ``FlyoutMenu`` built inside it, which Quasar positions against it."""
    menus = [el for el in anchor.descendants() if isinstance(el, FlyoutMenu)]
    assert menus, "the anchor opens no menu"
    return menus[0]


def opens_a_menu(anchor: ui.element) -> bool:
    """Whether ``anchor`` has a menu to open."""
    return any(isinstance(el, FlyoutMenu) for el in anchor.descendants())


def greyed(anchor: ui.element) -> bool:
    """Whether ``anchor`` shows the disabled state of a menu anchor (design guide §2.11).

    ``opacity: 0.4`` with ``pointer-events: none``, and the ``hw-disabled`` marker the hover rule
    skips.
    """
    return (
        "hw-disabled" in anchor.classes
        and anchor.style.get("opacity") == "0.4"
        and anchor.style.get("pointer-events") == "none"
    )


def live(anchor: ui.element) -> bool:
    """Whether ``anchor`` shows none of the disabled state: no marker, no opacity, pointer events on."""
    return (
        "hw-disabled" not in anchor.classes
        and "opacity" not in anchor.style
        and "pointer-events" not in anchor.style
    )


# =============================================================================
# What the user does
# =============================================================================


async def hover(user: User, anchor: ui.element) -> FlyoutMenu:
    """Move the pointer onto ``anchor``, and wait until the menu it opens shows open; return the menu.

    A flyout opens after a short delay (``FLYOUT_OPEN_DELAY_S``), on a ``ui.timer``: the test waits
    for the menu, never for a time.
    """
    menu = flyout_of(anchor)
    send(user, anchor, "mouseenter")
    await eventually(lambda: menu.value is True)
    assert menu.value is True, "the anchor's menu did not open on hover"
    return menu


def stacking(value: str) -> int:
    """The z-index a browser computes for ``value`` on a page with the shell's stylesheet.

    ``value`` is a ``z-index`` as an element carries it: a number, ``var(--x, fallback)`` or
    ``calc(<that> + n)``. Each ``var()`` takes the value the shell's ``:root`` gives it
    (``STATIC_CSS``, the stylesheet the shell serves), itself resolved the same way, and its
    fallback when there is none.
    """
    from haywire.ui.app.shell import STATIC_CSS

    root = dict(re.findall(r"(--hw-z-[a-z-]+):\s*([^;]+);", STATIC_CSS))

    def resolve(text: str) -> int:
        text = text.strip()
        var = re.fullmatch(r"var\(\s*(--[a-z-]+)\s*(?:,\s*(.+?))?\s*\)", text)
        if var is not None:
            name, fallback = var.group(1), var.group(2)
            if name in root:
                return resolve(root[name])
            assert fallback is not None, f"{name} is not on the shell's :root and has no fallback"
            return resolve(fallback)
        calc = re.fullmatch(r"calc\(\s*(.+)\s+([+-])\s+(\d+)\s*\)", text)
        if calc is not None:
            left, right = resolve(calc.group(1)), int(calc.group(3))
            return left + right if calc.group(2) == "+" else left - right
        return int(text)

    return resolve(value.split("z-index:")[-1].strip().rstrip(";"))


def open_by_click(user: User, anchor: ui.element) -> FlyoutMenu:
    """Click ``anchor`` as the browser does for a menu Quasar opens itself; return the menu.

    Quasar toggles a ``QMenu`` on its anchor's click in the browser and reports it to the server
    as ``update:model-value``, then ``show``. The user simulation runs no Quasar, so both are
    delivered here.
    """
    menu = flyout_of(anchor)
    send(user, menu, "update:model-value", True)
    send(user, menu, "show")
    return menu
