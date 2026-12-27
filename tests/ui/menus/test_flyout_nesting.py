"""``hui.submenu_row`` and ``hui.flyout``: anchors that open a flyout on hover, one open path at a time.

Drawn in a context menu's popup on a page, as a host draws them, with panels for content
(``tests/ui/menus/on_menu.py``). A user hovers an anchor and leaves it, as the browser reports it, and
the test reads which menus show open and how each anchor looks.

The expected values come from:

- the docstrings of ``flyout.py``: ``open_on_hover`` (the delay, the sibling and cascade close,
  the pending open cancelled on leave and torn down with its anchor), ``SubmenuRow`` and
  ``FlyoutIcon`` (a disabled row creates no flyout; an empty body greys its anchor; a body of
  nested rows is not empty), and the ``_in_flyout_body`` note (at a host's top level a row or an
  icon counts once its body drew, and not before);
- the design guide: §2.11 (a greyed anchor is ``opacity: 0.4; pointer-events: none``), §8.8b (a
  disabled row keeps its pointer events, so its tooltip opens) and §8.8c (a ~120 ms debounce);
- ADR 0029 (*Routing*: a popup opens when a leaf drew; a hosting row is a container).

``tests/ui/panel/test_submenu_sibling_groups.py`` checks the sibling rule for rows drawn by panels
that never heard of each other, and ``tests/ui/panel/test_render_surface.py`` the leaf count
through nested surfaces.
"""

from __future__ import annotations

from typing import Any

import pytest
from nicegui import ui

from haywire.ui import elements as hui
from haywire.ui.panel.host_rendering import counting_leaves
from tests.ui.menus.on_menu import (
    flyout_of,
    greyed,
    hover,
    icon_anchor,
    in_popup,
    leaf,
    live,
    opens_a_menu,
    submenu_rows,
)
from tests.ui.panel.on_form import draw_form
from tests.ui.panel.on_panels import drawn
from tests.ui.widget.on_page import send

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


def _anchor(box: ui.element, kind: str) -> ui.element:
    """The one anchor of ``kind`` drawn in ``box``: a submenu row's row, or a flyout icon's button."""
    if kind == "row":
        (row,) = submenu_rows(box)
        return row
    return icon_anchor(box, "more_horiz")


def _draw_anchor(kind: str, ctx: Any, *, content: bool = True) -> None:
    """Draw one anchor of ``kind`` whose body holds a leaf panel, or nothing."""
    opened = hui.submenu_row("Image") if kind == "row" else hui.flyout("more_horiz", tooltip="More")
    with opened:
        if content:
            leaf(ctx, "inside")


_KINDS = pytest.mark.parametrize("kind", ["row", "icon"])


# =============================================================================
# Opening on hover
# =============================================================================


@_KINDS
async def test_hovering_an_anchor_opens_its_flyout_after_the_delay(user, ctx, kind):
    """Closed when drawn, still closed right after the pointer enters, open once the delay passed."""
    menu = await in_popup(user, lambda: _draw_anchor(kind, ctx))
    anchor = _anchor(menu.box, kind)
    flyout = flyout_of(anchor)
    assert flyout.value is False

    send(user, anchor, "mouseenter")
    assert flyout.value is False, "the flyout opened with no delay"

    await hover(user, anchor)


async def test_leaving_an_anchor_before_the_delay_opens_nothing(user, ctx):
    """A fast diagonal path across a row must not flip it open.

    The two rows are in boxes of their own, so opening one closes nothing in the other. The second
    is hovered after the first was left, with the same delay: once it shows open, the first row's
    open would have fired too.
    """

    def draw() -> None:
        for name in ("Crossed", "Reached"):
            with ui.row(), hui.open_flyout_group(), hui.submenu_row(name):
                leaf(ctx, name)

    form = await draw_form(user, draw)
    crossed, reached = submenu_rows(form.box)

    send(user, crossed, "mouseenter")
    send(user, crossed, "mouseleave")
    await hover(user, reached)

    assert flyout_of(crossed).value is False


async def test_a_pending_open_goes_with_its_anchor(user, ctx):
    """An anchor deleted while its open is pending leaves no timer behind.

    The timer is parented to the anchor, so it is torn down with it rather than firing into a
    deleted slot (``.insights/feedback_nicegui_async.md``, *a ui.timer can outlive the slot it was
    created in*).
    """
    menu = await in_popup(user, lambda: _draw_anchor("row", ctx))
    (row,) = submenu_rows(menu.box)
    send(user, row, "mouseenter")
    assert [el for el in user.client.elements.values() if isinstance(el, ui.timer)], "no open is pending"

    with user.client:
        row.delete()

    assert [el for el in user.client.elements.values() if isinstance(el, ui.timer)] == []


async def test_opening_a_root_row_closes_the_other_root_rows_whole_subtree(user, ctx):
    """One open path from the root: opening Export closes Image and Filters, open beneath it.

    A sibling group per row, rather than per box, would leave Filters (and so Image) open.
    """

    def draw() -> None:
        with hui.submenu_row("Image"):
            with hui.submenu_row("Filters"):
                leaf(ctx, "blur")
            with hui.submenu_row("Adjust"):
                leaf(ctx, "brightness")
        with hui.submenu_row("Export"):
            leaf(ctx, "png")

    menu = await in_popup(user, draw)
    image, filters, _adjust, export = submenu_rows(menu.box)

    await hover(user, image)
    await hover(user, filters)
    await hover(user, export)

    assert flyout_of(image).value is False
    assert flyout_of(filters).value is False


async def test_opening_a_row_in_a_flyout_closes_its_sibling_there_and_keeps_its_parent_open(user, ctx):
    """The rows of one flyout body are siblings of each other, not of the row that opened it."""

    def draw() -> None:
        with hui.submenu_row("Image"):
            with hui.submenu_row("Filters"):
                leaf(ctx, "blur")
            with hui.submenu_row("Adjust"):
                leaf(ctx, "brightness")

    menu = await in_popup(user, draw)
    image, filters, adjust = submenu_rows(menu.box)

    await hover(user, image)
    await hover(user, filters)
    await hover(user, adjust)

    assert flyout_of(filters).value is False
    assert flyout_of(image).value is True


# =============================================================================
# A disabled row
# =============================================================================


async def test_a_disabled_row_is_greyed_and_opens_nothing(user):
    menu = await in_popup(user, lambda: hui.submenu_row("Export", enabled=False))
    (row,) = submenu_rows(menu.box)

    assert "hw-disabled" in row.classes
    assert row.style.get("opacity") == "0.4"
    assert not opens_a_menu(row)


async def test_a_disabled_row_keeps_its_pointer_events(user):
    """So a tooltip saying why it is greyed still opens (design guide §8.8b).

    Only an anchor greyed by an empty body blinds itself: there it is what keeps the empty flyout
    shut. A disabled row has no flyout to keep shut.
    """
    menu = await in_popup(user, lambda: hui.submenu_row("Export", enabled=False))
    (row,) = submenu_rows(menu.box)
    assert "hw-disabled" in row.classes

    assert "pointer-events" not in row.style


async def test_a_disabled_row_refuses_a_body(user):
    """A disabled row has no flyout, so it is called bare (its docstring).

    A body written for it would draw nowhere the user can reach; entering it is refused instead.
    """

    def draw() -> None:
        with hui.submenu_row("Export", enabled=False):
            pass

    with pytest.raises(RuntimeError):
        await in_popup(user, draw)


# =============================================================================
# An empty body greys its anchor
# =============================================================================


@_KINDS
async def test_an_anchor_whose_body_drew_nothing_is_greyed(user, ctx, kind):
    menu = await in_popup(user, lambda: _draw_anchor(kind, ctx, content=False))

    assert greyed(_anchor(menu.box, kind))


@_KINDS
async def test_an_empty_anchor_after_a_panel_at_its_level_is_still_greyed(user, ctx, kind):
    """An anchor counts its own body only: what its level drew before it is not its content."""

    def draw() -> None:
        leaf(ctx, "before")
        _draw_anchor(kind, ctx, content=False)

    menu = await in_popup(user, draw)

    assert greyed(_anchor(menu.box, kind))


@_KINDS
async def test_an_anchor_whose_body_drew_a_panel_stays_live(user, ctx, kind):
    menu = await in_popup(user, lambda: _draw_anchor(kind, ctx))
    anchor = _anchor(menu.box, kind)
    assert drawn(flyout_of(anchor)) == ["inside"]

    assert live(anchor)


@pytest.mark.parametrize("nested", ["greyed row", "empty flyout icon"])
async def test_a_row_whose_body_holds_only_a_nested_anchor_stays_live(user, nested):
    """A nested anchor is drawn content, greyed or not: a hosting row whose body is only further rows
    (a ``GraphContextPanel``'s shape) is no empty box.
    """

    def draw() -> None:
        with hui.submenu_row("Image"):
            if nested == "greyed row":
                hui.submenu_row("Unavailable", enabled=False)
            else:
                with hui.flyout("tune"):
                    pass

    menu = await in_popup(user, draw)
    image = submenu_rows(menu.box)[0]

    assert live(image)


# =============================================================================
# What an icon counts for at a host's top level
# =============================================================================


async def _count_at_the_top_level(user: Any, ctx: Any, kind: str, *, leaves: int) -> int:
    """Draw one anchor of ``kind`` with ``leaves`` leaf panels in its body at a popup's top level; return
    the leaf count the host reads there (``counting_leaves``, as ``BaseContextMenuProvider`` reads it).
    """
    counted: list[int] = []

    def draw() -> None:
        with counting_leaves() as count:
            with hui.open_flyout_group():
                opened = (
                    hui.submenu_row("Image") if kind == "row" else hui.flyout("more_horiz", tooltip="More")
                )
                with opened:
                    for n in range(leaves):
                        leaf(ctx, f"leaf{n}")
            counted.append(count())

    await draw_form(user, draw)
    (total,) = counted
    return total


@_KINDS
async def test_an_empty_anchor_at_a_hosts_top_level_counts_as_no_content(user, ctx, kind):
    """A popup holding only one empty anchor must not open around a greyed control (ADR 0029)."""
    assert await _count_at_the_top_level(user, ctx, kind, leaves=0) == 0


@_KINDS
async def test_an_anchor_whose_body_drew_counts_once_at_a_hosts_top_level(user, ctx, kind):
    """A menu of hosting anchors alone (an edge selection's Style and ⋯, a menu of submenu rows) still
    opens: the anchor is content once its body drew, and counts once, not once per leaf (#675).
    """
    assert await _count_at_the_top_level(user, ctx, kind, leaves=2) == 1
