"""The overlay ladder as the elements carry it: a flyout above Quasar's menus, a select lifting nothing.

A Quasar ``QMenu`` (a select's options, a context menu, a colour picker) sits at Quasar's
interaction tier, z-index 6000, and a ``Popup`` card below it, so a menu opened inside a popup
clears the card with no help. A flyout is a ``QMenu`` opened from inside a ``QMenu``, one rung
higher. Each element is drawn on a page under NiceGUI's user simulation, and the z-index it carries
is resolved against the stylesheet the shell serves (``on_menu.stacking``).

The expected values come from the design guide, §2.9 (the ladder: the interaction tier at 6000,
a flyout one rung above it, nothing at or above Quasar's feedback tier at 9000) and §8.18 (the
select's chrome: ``dense``, ``text-sm``, ``min-width: 160px``), and from the docstring of
``select_field`` (no stacking parameter: a select never lifts itself).

What only a browser shows stays in the browser tier: that a menu opened inside a ``Popup`` paints
over the card (``tests/ui/harness/test_popup_menu_stacking.py``). The card's z-index is set by the
component (``popup.vue``), not sent by the server.
"""

from __future__ import annotations

from typing import Any

import pytest
from nicegui import ui

from haywire.ui import elements as hui
from tests.ui.menus.on_menu import flyout_of, in_popup, leaf, stacking, submenu_rows
from tests.ui.panel.on_form import draw_form

pytestmark = [pytest.mark.anyio]

#: Quasar's interaction tier (``QMenu``, ``QDialog``) and its feedback tier (``QTooltip``), §2.9.
_QUASAR_INTERACTION = 6000
_QUASAR_FEEDBACK = 9000


async def _select(user: Any, **kwargs: Any) -> ui.select:
    built: list[ui.select] = []
    await draw_form(user, lambda: built.append(hui.select_field(**kwargs)))
    (select,) = built
    return select


@pytest.mark.unit
async def test_a_select_field_lifts_nothing_of_its_own(user):
    """Inside a popup its own 6000 already clears the card, and inside a dropdown the dropdown lifts
    it. A select that lifted itself would float a panel's options over overlays it belongs under.
    """
    select = await _select(user, options=["a", "b"])

    assert "popup-content-style" not in select.props


@pytest.mark.unit
async def test_a_select_field_is_a_dense_small_select_of_a_minimum_width(user):
    select = await _select(user, options=["a"])

    assert select.props.get("dense") is True
    assert "text-sm" in select.classes
    assert select.style.get("min-width") == "160px"


@pytest.mark.integration
async def test_a_flyout_opens_above_quasars_menus_and_below_its_tooltips(user, ctx):
    """A tie with the menu it was opened from would leave the order to portal insertion."""

    def draw() -> None:
        with hui.submenu_row("Image"):
            leaf(ctx)

    menu = await in_popup(user, draw)
    (row,) = submenu_rows(menu.box)

    assert _QUASAR_INTERACTION < stacking(flyout_of(row).style["z-index"]) < _QUASAR_FEEDBACK


@pytest.mark.integration
async def test_a_select_lifted_inside_a_dropdown_stays_below_quasars_tooltips(user, ctx):
    """A toast or a tooltip must stay visible over anything the app draws."""
    built: list[ui.select] = []

    def draw() -> None:
        with hui.dropdown("tune"):
            leaf(ctx, draw=lambda: built.append(hui.select_field(options=["a", "b"])))

    await in_popup(user, draw)
    (select,) = built

    assert stacking(select.props["popup-content-style"]) < _QUASAR_FEEDBACK
