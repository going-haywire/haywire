"""A drawn settings form follows its bag, and lets go of it when it is deleted.

The expected behaviour is ``render_settings``'s docstring: the form subscribes to its bag, so a change
made elsewhere (another tab, a worker, a mirror) shows in place, and the subscription is removed when
the form leaves the page. A panel redraws by clearing its content and drawing the form again on the
same bag, so a redraw must leave one live form, and a form deleted must leave nothing of itself
behind (a subscription closed over deleted elements leaks on every redraw).

The form is drawn on a page for a real session; a test writes the bag as other code does, and reads
the number field the page shows.
"""

from __future__ import annotations

import gc
import weakref
from typing import Any

import pytest

from haywire.barn.builtin.types import FLOAT
from haywire.core.settings import Settings, setting
from haywire.ui.components.number.drag import NumberDrag
from haywire.ui.panel.render_utils import render_settings
from tests.ui.panel.on_form import Form, draw_form, draw_forms, label_of

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


class _Bag(Settings):
    gain = setting[FLOAT](1.0, label="Gain")


def _drag(form: Form) -> NumberDrag:
    (drag,) = [el for el in form.row("gain").descendants() if isinstance(el, NumberDrag)]
    return drag


def _shown(form: Form) -> tuple[float, bool]:
    """What the gain row shows: its number field's value, and whether its label marks a value of its own.

    The widget hears its cell itself; the mark is the form's, redrawn from its subscription to the bag.
    """
    return float(_drag(form).value), label_of(form.row("gain")).startswith("•")


def _released(ref: weakref.ref[Any]) -> bool:
    gc.collect()
    return ref() is None


async def test_a_write_from_elsewhere_shows_in_the_form(user, ctx):
    bag = _Bag()
    form = await draw_form(user, lambda: render_settings(ctx, bag, route=None))

    bag.gain = 4.0

    assert _shown(form) == (4.0, True)


async def test_a_redrawn_form_follows_the_bag_and_the_old_one_is_released(user, ctx):
    bag = _Bag()
    form = await draw_form(user, lambda: render_settings(ctx, bag, route=None))
    old: list[weakref.ref[Any]] = [weakref.ref(form.row("gain")), weakref.ref(_drag(form))]

    form.redraw()
    bag.gain = 4.0

    assert _shown(form) == (4.0, True)
    assert all(_released(ref) for ref in old), "the bag still holds the deleted form"


async def test_a_deleted_form_is_released(user, ctx):
    bag = _Bag()
    form = await draw_form(user, lambda: render_settings(ctx, bag, route=None))
    drawn: list[weakref.ref[Any]] = [weakref.ref(form.row("gain")), weakref.ref(_drag(form))]

    form.remove()

    assert all(_released(ref) for ref in drawn), "the bag still holds the deleted form"


async def test_deleting_one_form_of_a_bag_leaves_another_live(user, ctx):
    """Two windows show one bag: closing one must not unsubscribe the other."""
    bag = _Bag()
    closed, kept = await draw_forms(
        user, lambda: render_settings(ctx, bag, route=None), lambda: render_settings(ctx, bag, route=None)
    )

    closed.remove()
    bag.gain = 4.0

    assert _shown(kept) == (4.0, True)
