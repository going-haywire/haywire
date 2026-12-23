"""Who sees a panel: its ``requires=`` tier, checked by the gate every host goes through (ADR 0027, 0029).

A principal sees a panel whose tier its own tier reaches: view < operate < edit < admin (ADR 0051).
A panel denied by its tier is never polled and never drawn, by ``draw()`` or ``draw_disabled()``:
a greyed entry would advertise what the principal may not have. A panel that declares no tier, or has no
identity at all, requires edit. The expected values are those rules, from ADR 0027, ADR 0029,
the panel canon (*Rules*) and the docstrings of ``@panel`` and ``required_tier``.

The panels are real ``@panel`` classes (``on_panels.probe_panel``), drawn on a page as a host
draws them, or registered from a library's folder; the context is a real session's. The
principal's tier is the one thing stood in for: the studio reads it from its roster, a file
under ``~/.haywire`` (the ``tier`` fixture).
"""

from __future__ import annotations

from typing import Any

import pytest
from nicegui import ui

from haywire.core.access import AccessTier
from haywire.ui.panel import BasePanel
from haywire.ui.panel.host_rendering import partition_panels, render_panel, visible_panels
from haywire.ui.panel.layout import PanelLayout
from tests.ui.panel.on_form import draw_form
from tests.ui.panel.on_panels import LIBRARY_PRELUDE, drawn, probe_panel

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


def _one_of_each() -> list[type[BasePanel]]:
    return [
        probe_panel("ViewP", requires=AccessTier.VIEW),
        probe_panel("OperateP", requires=AccessTier.OPERATE),
        probe_panel("EditP", requires=AccessTier.EDIT),
        probe_panel("AdminP", requires=AccessTier.ADMIN),
    ]


def _names(panels: list[type[BasePanel]]) -> list[str]:
    return [p.__name__ for p in panels]


async def _render(user: Any, panel_cls: type[BasePanel], ctx: Any, **kwargs: Any) -> tuple[bool, list[str]]:
    """Draw ``panel_cls`` on a page as a host does; return what ``render_panel`` answered, and what drew."""
    answered: list[bool] = []

    def draw() -> None:
        answered.append(render_panel(panel_cls, ctx, PanelLayout(ui.column()), **kwargs))

    form = await draw_form(user, draw)
    return answered[0], drawn(form.box)


# =============================================================================
# Which panels a principal sees
# =============================================================================


@pytest.mark.parametrize(
    ("held", "sees"),
    [
        (AccessTier.VIEW, ["ViewP"]),
        (AccessTier.OPERATE, ["ViewP", "OperateP"]),
        (AccessTier.EDIT, ["ViewP", "OperateP", "EditP"]),
        (AccessTier.ADMIN, ["ViewP", "OperateP", "EditP", "AdminP"]),
    ],
)
async def test_a_principal_sees_the_panels_its_tier_reaches(ctx, tier, held, sees):
    """Each case has a panel at the principal's own tier, the boundary, and one on each side where it can."""
    tier(held)

    assert _names(visible_panels(_one_of_each(), ctx)) == sees


async def test_a_denied_panels_poll_never_runs(ctx, tier):
    """A denied panel's ``poll()`` may read state the principal has no business touching."""
    polled: list[str] = []
    panels = [
        probe_panel("AdminP", requires=AccessTier.ADMIN, polled=polled),
        probe_panel("ViewP", requires=AccessTier.VIEW, polled=polled),
    ]
    tier(AccessTier.VIEW)

    partition_panels(panels, ctx)

    assert polled == ["ViewP"]


async def test_a_panel_that_does_not_apply_stays_hidden_from_an_admin(ctx, tier):
    tier(AccessTier.ADMIN)

    assert visible_panels([probe_panel("Hidden", requires=AccessTier.VIEW, poll=False)], ctx) == []


async def test_a_denied_panel_is_not_offered_greyed_either(ctx, tier):
    """``partition_panels`` drops a denied panel from both lists: the greyed one would advertise it."""
    allowed = probe_panel("EditP", requires=AccessTier.EDIT, poll=False, disabled_draw=True)
    denied = probe_panel("AdminP", requires=AccessTier.ADMIN, poll=False, disabled_draw=True)
    tier(AccessTier.EDIT)

    assert partition_panels([allowed, denied], ctx) == ([], [allowed])


@pytest.mark.parametrize(("held", "sees"), [(AccessTier.OPERATE, []), (AccessTier.EDIT, ["Undeclared"])])
async def test_a_panel_that_declares_no_tier_requires_edit(ctx, tier, held, sees):
    tier(held)

    assert _names(visible_panels([probe_panel("Undeclared")], ctx)) == sees


@pytest.mark.parametrize(("held", "sees"), [(AccessTier.OPERATE, []), (AccessTier.EDIT, ["Bare"])])
async def test_a_panel_with_no_identity_requires_edit(ctx, tier, held, sees):
    """A class caught mid-reload, or built by hand, has no ``class_identity``: it fails closed, at edit."""

    class Bare(BasePanel):
        def draw(self, ctx: Any, layout: Any) -> None: ...

    tier(held)

    assert _names(visible_panels([Bare], ctx)) == sees


# =============================================================================
# render_panel refuses a denied panel itself
# =============================================================================


async def test_render_panel_draws_a_panel_the_principal_may_see(user, ctx, tier):
    tier(AccessTier.VIEW)

    assert await _render(user, probe_panel("ViewP", requires=AccessTier.VIEW), ctx) == (True, ["ViewP"])


async def test_render_panel_refuses_a_denied_panel_a_host_did_not_filter(user, ctx, tier):
    """``render_panel`` is public: a new host may reach it without ``partition_panels`` first."""
    tier(AccessTier.EDIT)

    assert await _render(user, probe_panel("AdminP", requires=AccessTier.ADMIN), ctx) == (False, [])


async def test_render_panel_refuses_a_denied_panel_its_greyed_draw_too(user, ctx, tier):
    """The disabled path draws through ``draw_disabled()``, which a denied panel must not reach either."""
    allowed = probe_panel("EditP", requires=AccessTier.EDIT, poll=False, disabled_draw=True)
    denied = probe_panel("AdminP", requires=AccessTier.ADMIN, poll=False, disabled_draw=True)
    tier(AccessTier.EDIT)

    assert await _render(user, allowed, ctx, disabled=True) == (True, ["EditP:disabled"])
    assert await _render(user, denied, ctx, disabled=True) == (False, [])


# =============================================================================
# A nested surface is gated as a host's is
# =============================================================================

_NESTED = (
    LIBRARY_PRELUDE
    + """
class Outer(Surface):
    id = surface_id("outer")


class Inner(Surface):
    id = surface_id("inner")


@panel(surface=Outer, hosts=(Inner,), label="Host", requires=AccessTier.VIEW)
class Host(BasePanel):
    def draw(self, ctx, layout):
        with layout:
            self.render_surface(Inner, ctx)


@panel(surface=Inner, label="ViewP", order=10, requires=AccessTier.VIEW)
class ViewP(BasePanel):
    def draw(self, ctx, layout):
        with layout:
            mark("ViewP")


@panel(surface=Inner, label="AdminP", order=20, requires=AccessTier.ADMIN)
class AdminP(BasePanel):
    def draw(self, ctx, layout):
        with layout:
            mark("AdminP")


@panel(surface=Inner, label="AdminGreyed", order=30, requires=AccessTier.ADMIN)
class AdminGreyed(BasePanel):
    @classmethod
    def poll(cls, ctx):
        return False

    def draw(self, ctx, layout):
        with layout:
            mark("AdminGreyed")

    def draw_disabled(self, ctx, layout):
        with layout:
            mark("AdminGreyed:disabled")
"""
)


async def test_a_nested_surface_shows_a_principal_only_its_tiers_panels(user, ctx, tier, panel_library):
    """``render_surface`` draws a hosted surface's panels through the same gate as the outer hosts."""
    lib = panel_library({"nested": _NESTED})
    tier(AccessTier.VIEW)

    form = await draw_form(
        user,
        lambda: render_panel(
            lib.panel("nested", "Host"), ctx, PanelLayout(ui.column()), registry=lib.registry
        ),
    )

    assert drawn(form.box) == ["ViewP"]
    tier(AccessTier.ADMIN)
    form.redraw()
    assert drawn(form.box) == ["ViewP", "AdminP", "AdminGreyed:disabled"]
