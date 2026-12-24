"""A settings form draws a category named "advanced", whatever its case, closed; every other one open.

The expected behaviour is ``_render_grouped``'s docstring ("category 'advanced' is initially closed,
all others open"), which ``render_settings``, ``render_schema`` and ``render_keys`` all lay their
rows out with. ``hui.category_group`` opens a section by default, so a form that passed nothing
would draw "advanced" open too.

The form is drawn on a page for a real session's context (``on_form.draw_form``) over a real
``SettingsRegistry``; a test reads whether each category's section is open (its expansion's value).
"""

from __future__ import annotations

import pytest
from nicegui import ui
from nicegui.testing import User

from haywire.barn.builtin.types import STRING
from haywire.core.session.context import SessionContext
from haywire.core.settings import SettingsRegistry, setting
from haywire.core.settings.settings_framework import FrameworkSettings
from haywire.ui.panel.render_utils import render_schema
from tests.ui.panel.on_form import draw_form

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


class _DefaultOpenBag(FrameworkSettings, namespace="test.render_grouped_default_open"):
    network_field = setting[STRING]("n", label="Network Field", category="network", order=1)
    advanced_field = setting[STRING]("a", label="Advanced Field", category="advanced", order=2)
    upper_advanced_field = setting[STRING]("u", label="Upper Advanced", category="Advanced", order=3)
    other_field = setting[STRING]("o", label="Other Field", category="other", order=4)


@pytest.fixture(scope="module")
def registry() -> SettingsRegistry:
    """A registry holding the schema; the tests only read it."""
    reg = SettingsRegistry()
    reg.register_schema(_DefaultOpenBag)
    return reg


async def _open_by_category(user: User, ctx: SessionContext, registry: SettingsRegistry) -> dict[str, bool]:
    """Each category's section: whether it is open."""
    form = await draw_form(user, lambda: render_schema(ctx, _DefaultOpenBag, registry))
    sections = {}
    for category in ("network", "advanced", "Advanced", "other"):
        (expansion,) = [el for el in form.group(category).descendants() if isinstance(el, ui.expansion)]
        sections[category] = bool(expansion.value)
    return sections


async def test_the_advanced_category_is_drawn_closed_and_the_others_open(user, ctx, registry):
    sections = await _open_by_category(user, ctx, registry)

    assert sections["advanced"] is False
    assert sections["network"] is True
    assert sections["other"] is True


async def test_the_advanced_category_is_closed_whatever_its_case(user, ctx, registry):
    sections = await _open_by_category(user, ctx, registry)

    assert sections["Advanced"] is False
