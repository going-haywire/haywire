"""A bag's form lays its rows out in declaration order, a category interrupted by another opening again.

The expected layout is ``render_settings``'s docstring and the comment beside its row walk: the rows
follow the fields' declaration (base class first), never ``order=`` or the category's name, and a
category is not gathered into one section: the first time a category appears a section opens, and
the same category after another one opens a second section. ``root`` has no place of its own.

The form is drawn on a page for a real session's context (``on_form.draw_form``); a test reads the
sections and rows off the page in order (``Form.layout``).
"""

from __future__ import annotations

import pytest
from nicegui.testing import User

from haywire.barn.builtin.types import BOOL, INT, STRING
from haywire.core.session.context import SessionContext
from haywire.core.settings import Settings, setting
from haywire.ui.panel.render_utils import render_settings
from tests.ui.panel.on_form import draw_form

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


class _OrderingBag(Settings):
    """Declared neither by category name nor by ``order=``: z, a, a, b, a."""

    zebra = setting[STRING]("z", label="Zebra", category="z", order=5)
    apple = setting[STRING]("a", label="Apple", category="a", order=1)
    mango = setting[STRING]("m", label="Mango", category="a", order=4)
    banana = setting[STRING]("b", label="Banana", category="b", order=2)
    kiwi = setting[STRING]("k", label="Kiwi", category="a", order=3)


class _RootSecondBag(Settings):
    first = setting[BOOL](True, label="First", category="alpha")
    second = setting[BOOL](True, label="Second", category="root")


class _BaseBag(Settings):
    base_field = setting[INT](1, label="Base Field", category="shared")


class _SubBag(_BaseBag):
    sub_field = setting[INT](2, label="Sub Field", category="shared")


async def _layout(user: User, ctx: SessionContext, bag: Settings) -> list[tuple[str, str]]:
    form = await draw_form(user, lambda: render_settings(ctx, bag, route=None))
    return form.layout()


async def test_rows_follow_the_declaration_and_an_interrupted_category_opens_again(user, ctx):
    assert await _layout(user, ctx, _OrderingBag()) == [
        ("group", "z"),
        ("field", "zebra"),
        ("group", "a"),
        ("field", "apple"),
        ("field", "mango"),
        ("group", "b"),
        ("field", "banana"),
        ("group", "a"),
        ("field", "kiwi"),
    ]


async def test_the_root_category_keeps_its_declared_place(user, ctx):
    assert await _layout(user, ctx, _RootSecondBag()) == [
        ("group", "alpha"),
        ("field", "first"),
        ("group", "root"),
        ("field", "second"),
    ]


async def test_a_subclass_field_follows_the_base_class_fields(user, ctx):
    assert await _layout(user, ctx, _SubBag()) == [
        ("group", "shared"),
        ("field", "base_field"),
        ("field", "sub_field"),
    ]
