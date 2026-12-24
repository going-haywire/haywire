"""A registry form keeps a schema's declaration order; a form of keys sorts them by ``order=``.

The expected behaviour is the docstrings of ``render_schema`` and ``render_keys``:

- ``render_schema`` draws the fields a schema declares, in declaration order, and only those the
  registry knows: an order-preserving filter, never a re-sort, so a category interrupted by
  another opens a second section;
- ``render_keys`` draws every key under a prefix, which may come from several schemas with no
  shared declaration, sorted by category, then ``order=``, then key.

The form is drawn on a page for a real session's context (``on_form.draw_form``) over a real
``SettingsRegistry``; a test reads the sections and rows off the page in order (``Form.layout``).
"""

from __future__ import annotations

import pytest

from haywire.barn.builtin.types import STRING
from haywire.core.settings import SettingsRegistry, setting
from haywire.core.settings.settings_framework import FrameworkSettings
from haywire.ui.panel.render_utils import render_keys, render_schema
from tests.ui.panel.on_form import draw_form

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


class _SchemaOrderingBag(FrameworkSettings, namespace="test.schema_ordering"):
    """Declared neither by category name nor by ``order=``: z, a, a, b, a."""

    zebra = setting[STRING]("z", label="Zebra", category="z", order=5)
    apple = setting[STRING]("a", label="Apple", category="a", order=1)
    mango = setting[STRING]("m", label="Mango", category="a", order=4)
    banana = setting[STRING]("b", label="Banana", category="b", order=2)
    kiwi = setting[STRING]("k", label="Kiwi", category="a", order=3)


class _KeysBag(FrameworkSettings, namespace="test.keys_order"):
    """``z_field`` declared first, ``a_field`` first by ``order=``."""

    z_field = setting[STRING]("z", label="Z Field", category="shared", order=2)
    a_field = setting[STRING]("a", label="A Field", category="shared", order=1)


@pytest.fixture(scope="module")
def registry() -> SettingsRegistry:
    """A registry holding both schemas; the tests only read it."""
    reg = SettingsRegistry()
    reg.register_schema(_SchemaOrderingBag)
    reg.register_schema(_KeysBag)
    return reg


async def test_a_schema_form_follows_the_declaration_and_an_interrupted_category_opens_again(
    user, ctx, registry
):
    form = await draw_form(user, lambda: render_schema(ctx, _SchemaOrderingBag, registry))

    assert form.layout() == [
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


class _PartlyKnownBag(FrameworkSettings, namespace="test.partly_known"):
    known = setting[STRING]("k", label="Known", category="shared")
    unknown = setting[STRING]("u", label="Unknown", category="other")


async def test_a_schema_form_leaves_out_a_field_the_registry_does_not_know(user, ctx):
    """And its section with it: no header over nothing."""
    reg = SettingsRegistry()
    reg.register_schema(_PartlyKnownBag)
    reg.undefine("test.partly_known.unknown")

    form = await draw_form(user, lambda: render_schema(ctx, _PartlyKnownBag, reg))

    assert form.layout() == [("group", "shared"), ("field", "known")]


async def test_a_form_of_keys_sorts_them_by_order_not_by_declaration(user, ctx, registry):
    form = await draw_form(user, lambda: render_keys(ctx, "test.keys_order", registry))

    assert [name for kind, name in form.layout() if kind == "field"] == ["a_field", "z_field"]
