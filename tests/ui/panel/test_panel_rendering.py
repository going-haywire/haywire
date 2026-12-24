"""How a host draws its panels: which apply, in what order, and what a failing panel leaves (ADR 0029).

``visible_panels`` and ``partition_panels`` decide from ``poll()``, ``render_panel`` draws one
panel under the error boundary, and ``render_panels`` draws a surface's panels, the applicable and
the disabled interleaved by ``order``. The expected values come from their docstrings, the
``BasePanel`` docstrings and the panel canon (*Rules*): a ``poll()`` that raises counts as false;
a panel that raises shows an inline error and the host lives on; ``draw_disabled()`` runs when
``poll()`` is false and its default draws nothing; a menu does not reshuffle as the selection
changes; ``drawing_panel()`` names the panel whose ``draw()`` is running.

The panels are real ``@panel`` classes (``on_panels.probe_panel``) drawn on a page under NiceGUI's
user simulation, for a real session's context. Access tiers are ``test_panel_access.py``'s.
"""

from __future__ import annotations

from typing import Any

import pytest
from nicegui import ui

from haywire.core.errors.haywire_exception import HaywireException
from haywire.ui.panel import BasePanel
from haywire.ui.panel.host_rendering import (
    drawing_panel,
    partition_panels,
    render_panel,
    render_panels,
    visible_panels,
)
from haywire.ui.panel.layout import PanelLayout
from tests.ui.panel.on_form import Form, draw_form
from tests.ui.panel.on_panels import ProbeSurface, drawn, probe_panel

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


def _raise(error: Exception) -> Any:
    def on_draw(_panel: BasePanel, _ctx: Any) -> None:
        raise error

    return on_draw


def _errors(form: Form) -> list[ui.label]:
    """The inline errors drawn in the form, by the class ``hui.error_label`` gives them."""
    return [
        el for el in form.box.descendants() if isinstance(el, ui.label) and "hw-text-danger" in el.classes
    ]


async def _render(user: Any, ctx: Any, *panels: type[BasePanel], **kwargs: Any) -> tuple[list[bool], Form]:
    """Draw each of ``panels`` on one page with ``render_panel``, in order; return the answers and form."""
    answered: list[bool] = []

    def draw() -> None:
        layout = PanelLayout(ui.column())
        answered.extend(render_panel(p, ctx, layout, **kwargs) for p in panels)

    return answered, await draw_form(user, draw)


# =============================================================================
# Which panels apply
# =============================================================================


async def test_visible_panels_keeps_the_panels_that_apply_in_their_order(ctx):
    a, hidden, b = probe_panel("A"), probe_panel("Hidden", poll=False), probe_panel("B")

    assert visible_panels([b, hidden, a], ctx) == [b, a]


@pytest.mark.parametrize(
    "error", [ValueError("boom"), HaywireException("inner failure")], ids=["plain", "haywire"]
)
async def test_a_panel_whose_poll_raises_does_not_apply(ctx, error):
    """The boundary wraps a plain exception and passes a ``HaywireException`` on: two paths, one answer."""
    boom, ok = probe_panel("Boom", poll=error), probe_panel("Ok")

    assert partition_panels([boom, ok], ctx) == ([ok], [boom])


async def test_partition_panels_splits_on_poll_and_keeps_each_lists_order(ctx):
    a, b = probe_panel("A", order=10), probe_panel("B", poll=False, order=20)
    c, d = probe_panel("C", order=30), probe_panel("D", poll=False, order=40)

    assert partition_panels([a, b, c, d], ctx) == ([a, c], [b, d])


async def test_a_surface_draws_its_applying_and_disabled_panels_interleaved_by_order(user, ctx):
    """Applies-then-disabled would move a menu's rows each time the selection changes what applies."""
    panels = [
        probe_panel("AppliesLow", order=10),
        probe_panel("DisabledMid", poll=False, order=20, disabled_draw=True),
        probe_panel("AppliesHigh", order=30),
        probe_panel("DisabledFirst", poll=False, order=5, disabled_draw=True),
    ]

    def draw() -> None:
        applies, disabled = partition_panels(panels, ctx)
        render_panels(ProbeSurface, applies, disabled, ctx, PanelLayout(ui.column()))

    form = await draw_form(user, draw)

    assert drawn(form.box) == ["DisabledFirst:disabled", "AppliesLow", "DisabledMid:disabled", "AppliesHigh"]


# =============================================================================
# Drawing one panel
# =============================================================================


async def test_a_panel_that_raises_shows_an_error_and_the_next_panel_still_draws(user, ctx):
    bad = probe_panel("Bad", on_draw=_raise(RuntimeError("draw failed")))

    answered, form = await _render(user, ctx, bad, probe_panel("Next"))

    assert answered == [False, True]
    assert len(_errors(form)) == 1
    assert drawn(form.box) == ["Bad", "Next"]


async def test_a_panel_receives_the_host_it_is_drawn_for(user, ctx):
    """``self.actions`` is how a panel reaches its host's verbs."""
    seen: list[object] = []
    host = object()
    reader = probe_panel("Reader", on_draw=lambda p, _c: seen.append(p.actions))

    await _render(user, ctx, reader, actions_host=host)
    await _render(user, ctx, reader)

    assert seen == [host, None]


async def test_a_disabled_panel_with_no_disabled_look_draws_nothing(user, ctx):
    """The inherited ``draw_disabled()`` draws nothing, so a panel that polls false just vanishes."""
    answered, form = await _render(user, ctx, probe_panel("OnlyDraw", poll=False), disabled=True)

    assert answered == [False]
    assert drawn(form.box) == []


async def test_a_disabled_panel_draws_its_disabled_look_and_not_its_draw(user, ctx):
    """``draw_disabled()`` runs exactly when what ``draw()`` reads is missing."""
    both = probe_panel("Both", poll=False, disabled_draw=True)

    answered, form = await _render(user, ctx, both, disabled=True)

    assert answered == [True]
    assert drawn(form.box) == ["Both:disabled"]


# =============================================================================
# drawing_panel(): which panel is drawing
#
# A settings row's developer menu offers the source of the panel that drew it, and the dozen
# panels that draw settings don't pass themselves down (render_utils' Develop submenu).
# =============================================================================


async def test_drawing_panel_names_the_innermost_drawing_panel_and_none_outside(user, ctx):
    seen: list[tuple[str, Any]] = []
    inner = probe_panel("Inner", on_draw=lambda _p, _c: seen.append(("inner", drawing_panel())))

    def outer_draw(_panel: BasePanel, c: Any) -> None:
        seen.append(("outer", drawing_panel()))
        render_panel(inner, c, PanelLayout(ui.column()))
        seen.append(("after inner", drawing_panel()))

    outer = probe_panel("Outer", on_draw=outer_draw)
    before = drawing_panel()

    await _render(user, ctx, outer)

    assert before is None
    assert seen == [("outer", outer), ("inner", inner), ("after inner", outer)]
    assert drawing_panel() is None


async def test_after_a_panel_that_raises_the_panel_around_it_is_drawing_again(user, ctx):
    """A dead panel left published would be named as the drawer of whatever renders next."""
    seen: list[Any] = []
    boom = probe_panel("Boom", on_draw=_raise(RuntimeError("boom")))

    def outer_draw(_panel: BasePanel, c: Any) -> None:
        render_panel(boom, c, PanelLayout(ui.column()))
        seen.append(drawing_panel())

    outer = probe_panel("Outer", on_draw=outer_draw)

    await _render(user, ctx, outer)

    assert seen == [outer]
    assert drawing_panel() is None
