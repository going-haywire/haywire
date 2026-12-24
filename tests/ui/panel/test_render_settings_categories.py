"""``render_settings(categories=...)`` draws one slice of a bag, laid out as the whole bag is.

The expected behaviour is the ``categories`` argument of ``render_settings``'s docstring: a filter,
not a re-sort. The rows it keeps are in declaration order, grouped as an unfiltered form groups
them, whatever order the categories are named in; an unknown name selects nothing and the form
shows its empty state. The toolbar's Appearance dropdown draws a node's props this way.

The form is drawn on a page for a real session's context (``on_form.draw_form``); a test reads the
sections and rows off the page in order (``Form.layout``).
"""

from __future__ import annotations

from typing import Any

import pytest
from nicegui import ui
from nicegui.testing import User

from haywire.barn.builtin.types import BOOL, INT, STRING
from haywire.core.session.context import SessionContext
from haywire.core.settings import Settings, setting
from haywire.ui.panel.render_utils import render_settings
from tests.ui.panel.on_form import Form, draw_form

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


class _MixedBag(Settings):
    muted = setting[BOOL](False, category="state", order=10)
    skin = setting[STRING]("default", category="appearance", order=10)
    body_color = setting[STRING]("", category="appearance", order=20)
    comment = setting[STRING]("", category="annotation", order=10)
    pos_x = setting[INT](0, category="layout", order=10)


async def _form(user: User, ctx: SessionContext, **kwargs: Any) -> Form:
    bag = _MixedBag()
    return await draw_form(user, lambda: render_settings(ctx, bag, route=None, **kwargs))


async def test_only_the_named_category_is_drawn(user, ctx):
    form = await _form(user, ctx, categories=("appearance",))

    assert form.layout() == [("group", "appearance"), ("field", "skin"), ("field", "body_color")]


async def test_several_categories_keep_the_declaration_order_not_the_argument_order(user, ctx):
    form = await _form(user, ctx, categories=("layout", "state"))

    assert form.layout() == [("group", "state"), ("field", "muted"), ("group", "layout"), ("field", "pos_x")]


async def test_no_categories_draws_every_field(user, ctx):
    form = await _form(user, ctx)

    assert [name for kind, name in form.layout() if kind == "field"] == [
        "muted",
        "skin",
        "body_color",
        "comment",
        "pos_x",
    ]


async def test_an_unknown_category_draws_the_empty_state(user, ctx):
    form = await _form(user, ctx, categories=("nonexistent",))

    assert form.layout() == []
    assert [el for el in form.box.descendants() if isinstance(el, ui.label) and el.text], "the empty state"
