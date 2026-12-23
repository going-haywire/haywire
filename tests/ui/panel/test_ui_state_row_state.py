"""A settings row shows its field's ``UiState``, live, without a redraw of the form.

The expected behaviour is ``render_settings``'s docstring and the settings canon: ``DISABLED`` greys
the widget so it takes no input, ``HIDDEN`` removes the row, ``HIDE_WIDGET`` keeps the label and
hides the widget. The state is the field's effective one (``Settings._effective_ui_state``): the
state set on the bag, combined with its ``enabled_when`` and ``visible_when`` gates. A section whose
rows are all hidden hides with them. The combination itself is the bag's
(``tests/core/test_settings/test_ui_state.py``).

The form is drawn on a page for a real session; ``_set_ui_state`` is the bag's own API for a node
or a library to set a field's state (``Settings``' docstring), not a private member.
"""

from __future__ import annotations

import logging
from typing import Any

import pytest

from haywire.barn.builtin.types import BOOL, FLOAT
from haywire.core.settings import Settings, SettingsRegistry, UiState, setting
from haywire.core.settings.settings_framework import FrameworkSettings
from haywire.core.types.enums import StoreStrategy
from haywire.ui.panel.render_utils import render_schema, render_settings
from tests.ui.panel.on_form import Form, draw_form, label_of, takes_input, ui_state, widget_cells
from tests.ui.widget.on_page import shown

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


class ImperativeSettings(Settings):
    plain = setting[FLOAT](1.0, label="Plain")
    starts_disabled = setting[FLOAT](2.0, label="Starts Disabled", ui_state=UiState.DISABLED)
    starts_hidden = setting[FLOAT](3.0, label="Starts Hidden", ui_state=UiState.HIDDEN)


class GatedSettings(Settings):
    enable_color = setting[BOOL](True, label="Enable Color")
    exposure = setting[FLOAT](20000.0, label="Exposure", metadata={"enabled_when": ("enable_color", True)})
    manual_focus = setting[FLOAT](
        0.0, label="Manual Focus", metadata={"visible_when": ("enable_color", True)}
    )
    typo_gated = setting[FLOAT](1.0, label="Typo Gated", metadata={"enabled_when": ("does_not_exist", True)})


class CategorySettings(Settings):
    mode = setting[BOOL](True, label="Mode")
    adv_a = setting[FLOAT](
        1.0, label="Adv A", category="advanced", metadata={"visible_when": ("mode", True)}
    )
    adv_b = setting[FLOAT](
        2.0, label="Adv B", category="advanced", metadata={"visible_when": ("mode", True)}
    )


class HideWidgetSettings(Settings):
    shown = setting[FLOAT](1.0, label="Shown")
    widgetless = setting[FLOAT](2.0, label="Widgetless", ui_state=UiState.HIDE_WIDGET)


async def _form(user, ctx, bag: Settings) -> Form:
    return await draw_form(user, lambda: render_settings(ctx, bag, route=None))


# =============================================================================
# The state set on the bag
# =============================================================================


async def test_a_plain_row_is_shown_and_takes_input(user, ctx):
    form = await _form(user, ctx, ImperativeSettings())
    row = form.row("plain")

    assert ui_state(row) == "normal"
    assert shown(row)
    assert takes_input(row)


async def test_a_row_declared_disabled_is_shown_and_takes_no_input(user, ctx):
    form = await _form(user, ctx, ImperativeSettings())
    row = form.row("starts_disabled")

    assert ui_state(row) == "disabled"
    assert shown(row)
    assert not takes_input(row)


async def test_a_row_declared_hidden_is_not_shown(user, ctx):
    form = await _form(user, ctx, ImperativeSettings())

    assert not shown(form.row("starts_hidden"))


async def test_a_state_set_while_the_form_is_drawn_shows_at_once(user, ctx):
    bag = ImperativeSettings()
    form = await _form(user, ctx, bag)
    row = form.row("plain")

    bag._set_ui_state("plain", UiState.DISABLED)
    assert (shown(row), takes_input(row)) == (True, False)

    bag._set_ui_state("plain", UiState.HIDDEN)
    assert not shown(row)

    bag._set_ui_state("plain", UiState.NORMAL)
    assert (shown(row), takes_input(row)) == (True, True)


# =============================================================================
# The gates of the field's metadata
# =============================================================================


async def test_an_unmet_enabled_when_draws_the_row_disabled(user, ctx):
    bag = GatedSettings()
    bag.enable_color = False
    form = await _form(user, ctx, bag)

    assert ui_state(form.row("exposure")) == "disabled"
    assert not takes_input(form.row("exposure"))


async def test_an_unmet_visible_when_draws_the_row_hidden(user, ctx):
    bag = GatedSettings()
    bag.enable_color = False
    form = await _form(user, ctx, bag)

    assert not shown(form.row("manual_focus"))


async def test_met_gates_draw_their_rows_normal(user, ctx):
    form = await _form(user, ctx, GatedSettings())

    assert takes_input(form.row("exposure"))
    assert shown(form.row("manual_focus"))


async def test_a_change_of_the_controller_moves_both_gated_rows_at_once(user, ctx):
    bag = GatedSettings()
    form = await _form(user, ctx, bag)

    bag.enable_color = False
    assert not takes_input(form.row("exposure"))
    assert not shown(form.row("manual_focus"))

    bag.enable_color = True
    assert takes_input(form.row("exposure"))
    assert shown(form.row("manual_focus"))


async def test_a_gate_naming_no_field_is_ignored_with_a_warning(user, ctx, caplog):
    with caplog.at_level(logging.WARNING):
        form = await _form(user, ctx, GatedSettings())

    assert takes_input(form.row("typo_gated"))
    assert any("does_not_exist" in record.getMessage() for record in caplog.records)


# =============================================================================
# A section hides when all its rows do
# =============================================================================


async def test_a_section_is_shown_while_a_row_of_it_is(user, ctx):
    bag = CategorySettings()
    form = await _form(user, ctx, bag)
    group = form.group("advanced")

    bag._set_ui_state("adv_a", UiState.HIDDEN)
    assert shown(group)

    bag._set_ui_state("adv_b", UiState.HIDDEN)
    assert not shown(group)


async def test_a_section_hides_and_returns_with_its_rows(user, ctx):
    bag = CategorySettings()
    form = await _form(user, ctx, bag)
    group = form.group("advanced")

    bag.mode = False  # visible_when hides both advanced rows
    assert not shown(group)

    bag.mode = True
    assert shown(group)


async def test_a_section_whose_rows_are_hidden_at_the_draw_starts_hidden(user, ctx):
    bag = CategorySettings()
    bag.mode = False
    form = await _form(user, ctx, bag)

    assert not shown(form.group("advanced"))


# =============================================================================
# HIDE_WIDGET
# =============================================================================


class HideWidgetSchema(FrameworkSettings, namespace="test.ui_state_row_state"):
    """The same declaration as a registered schema, whose rows the registry path draws."""

    widgetless = setting[FLOAT](2.0, label="Widgetless", ui_state=UiState.HIDE_WIDGET)


def _bags_form(ctx: Any) -> None:
    render_settings(ctx, HideWidgetSettings(), route=None)


def _registry_rows(ctx: Any) -> None:
    registry = SettingsRegistry()
    registry.register_schema(HideWidgetSchema)
    render_schema(ctx, HideWidgetSchema, registry)


@pytest.mark.parametrize("draw", [_bags_form, _registry_rows], ids=["bag", "registry"])
async def test_a_row_declared_without_its_widget_keeps_its_label(user, ctx, draw):
    form = await draw_form(user, lambda: draw(ctx))
    row = form.row("widgetless")

    assert shown(row)
    assert widget_cells(row)
    assert not any(shown(cell) for cell in widget_cells(row))


async def test_hiding_the_widget_while_the_form_is_drawn_shows_at_once(user, ctx):
    bag = HideWidgetSettings()
    form = await _form(user, ctx, bag)
    row = form.row("shown")

    bag._set_ui_state("shown", UiState.HIDE_WIDGET)
    assert shown(row)
    assert not any(shown(cell) for cell in widget_cells(row))

    bag._set_ui_state("shown", UiState.NORMAL)
    assert takes_input(row)


# =============================================================================
# The label
# =============================================================================


class UnsavedSettings(Settings):
    kept = setting[FLOAT](1.0, label="Kept")
    computed = setting[FLOAT](2.0, label="Computed", store=StoreStrategy.NEVER)


async def test_a_field_the_graph_does_not_save_shows_no_mark_of_a_value_of_its_own(user, ctx):
    """``•`` says the field holds a value of its own, which a save records: a field never saved has none."""
    bag = UnsavedSettings()
    bag.kept = 5.0
    bag.computed = 7.0
    form = await _form(user, ctx, bag)

    assert label_of(form.row("kept")).startswith("•")
    assert not label_of(form.row("computed")).startswith("•")


class DescribedSettings(Settings):
    gain = setting[FLOAT](1.0, label="Gain", description="How loud\nin dB")


async def test_a_rows_label_carries_the_hover_tip_pins_use(user, ctx):
    """The name, the type and the description the bag declares (``set_hover_tip``)."""
    from haywire.ui.hover_tip import TIP_ATTR, TIP_DESC_ATTR, TIP_TYPE_ATTR

    form = await _form(user, ctx, DescribedSettings())
    (label,) = [el for el in form.row("gain").descendants() if TIP_ATTR in el.props]

    assert label.props[TIP_ATTR] == "gain"
    assert label.props[TIP_TYPE_ATTR] == "FLOAT"
    assert label.props[TIP_DESC_ATTR] == "How loud\nin dB"
