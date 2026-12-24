"""A registry form's row marks a workspace value and resets it to the global tier or the default.

The expected behaviour is the registry's tiers as ``SettingsRegistry`` documents them (default,
then the hand-edited global tier, then the workspace tier the studio writes) and the row's chrome
as ``render_settings``' docstring names it for a bag: a value set at the workspace tier marks the
row (``•``) and enables Reset; Reset clears the workspace tier alone, so the value falls back to
the global tier, or to the default. A global value is the user's own default: no mark, Reset
greyed. The row follows its key, so a workspace write from elsewhere (another tab, a reload of
the settings file) marks it without a redraw.

The form is drawn on a page for a real session's context (``on_form.draw_form``) over a real
``SettingsRegistry``; a test clicks the row menu's Reset as the user does, and reads the row and
the registry.
"""

from __future__ import annotations

import pytest
from nicegui.testing import User

from haywire.barn.builtin.types import STRING
from haywire.core.session.context import SessionContext
from haywire.core.settings import SettingsRegistry, setting
from haywire.core.settings.settings_framework import FrameworkSettings
from haywire.ui.panel.render_utils import render_schema
from tests.ui.panel.on_form import Form, choose, draw_form, enabled, label_of, row_menu

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

KEY = "test.registry_reset.flavour"


class _ResetBag(FrameworkSettings, namespace="test.registry_reset"):
    flavour = setting[STRING]("vanilla", label="Flavour")


@pytest.fixture
def registry() -> SettingsRegistry:
    """A registry of the one schema; each test sets its own tiers."""
    reg = SettingsRegistry()
    reg.register_schema(_ResetBag)
    return reg


async def _form(user: User, ctx: SessionContext, registry: SettingsRegistry) -> Form:
    return await draw_form(user, lambda: render_schema(ctx, _ResetBag, registry))


def _marked(form: Form) -> bool:
    return label_of(form.row("flavour")).startswith("•")


def _reset_enabled(form: Form) -> bool:
    return enabled(row_menu(form.row("flavour")).reset)


async def test_an_untouched_row_is_unmarked_and_its_reset_greyed(user, ctx, registry):
    form = await _form(user, ctx, registry)

    assert not _marked(form)
    assert not _reset_enabled(form)


async def test_a_workspace_value_marks_the_row_and_enables_reset(user, ctx, registry):
    registry.set_global(KEY, "chocolate", tier="workspace")

    form = await _form(user, ctx, registry)

    assert _marked(form)
    assert _reset_enabled(form)


async def test_a_global_value_alone_is_unmarked_and_its_reset_greyed(user, ctx, registry):
    registry.set_global(KEY, "strawberry", tier="global")

    form = await _form(user, ctx, registry)

    assert not _marked(form)
    assert not _reset_enabled(form)


async def test_reset_clears_the_workspace_tier_and_falls_back_to_the_global_one(user, ctx, registry):
    """The studio never writes the hand-edited global tier."""
    registry.set_global(KEY, "strawberry", tier="global")
    registry.set_global(KEY, "chocolate", tier="workspace")
    form = await _form(user, ctx, registry)

    choose(user, row_menu(form.row("flavour")).reset)

    assert not registry.get_global_tier(KEY, "workspace").is_set
    assert registry.get_global_tier(KEY, "global").value == "strawberry"
    assert registry.resolve(KEY) == ("strawberry", "global")
    assert registry.cell_for(KEY).get_value() == "strawberry"


async def test_reset_with_no_global_value_falls_back_to_the_default(user, ctx, registry):
    registry.set_global(KEY, "chocolate", tier="workspace")
    form = await _form(user, ctx, registry)

    choose(user, row_menu(form.row("flavour")).reset)

    assert registry.resolve(KEY) == ("vanilla", "default")
    assert registry.cell_for(KEY).get_value() == "vanilla"


async def test_reset_clears_the_mark_on_the_row_drawn(user, ctx, registry):
    registry.set_global(KEY, "chocolate", tier="workspace")
    form = await _form(user, ctx, registry)

    choose(user, row_menu(form.row("flavour")).reset)

    assert not _marked(form)
    assert not _reset_enabled(form)


async def test_reset_of_a_workspace_value_equal_to_the_global_one_clears_the_mark(user, ctx, registry):
    """The resolved value does not move, so the registry sends no change: only the reset clears the mark."""
    registry.set_global(KEY, "strawberry", tier="global")
    registry.set_global(KEY, "strawberry", tier="workspace")
    form = await _form(user, ctx, registry)
    assert _marked(form)

    choose(user, row_menu(form.row("flavour")).reset)

    assert not registry.get_global_tier(KEY, "workspace").is_set
    assert not _marked(form)
    assert not _reset_enabled(form)


async def test_a_workspace_write_from_elsewhere_marks_the_row_drawn(user, ctx, registry):
    form = await _form(user, ctx, registry)

    registry.set_global(KEY, "chocolate", tier="workspace")

    assert _marked(form)
    assert _reset_enabled(form)
