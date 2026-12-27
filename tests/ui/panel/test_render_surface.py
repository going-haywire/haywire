"""``BasePanel.render_surface``, the nesting call: a panel draws a surface of its own (ADR 0029).

Each guard is a decision that fails silently if it regresses, so each has a test. In the order
``render_surface`` takes them, from its docstring and the panel canon (*Rules*):

- a surface the panel does not declare in ``hosts=`` draws an inline error, not its panels;
- a surface already on the render path draws an inline error: the cycle stops there; one drawn
  before it, beside it, has left the path and draws again;
- a surface whose ``poll()`` is false draws nothing, and no error;
- the host is piped down (``self.actions``), never inferred, and must satisfy the surface's
  ``provides``, or an inline error draws instead;
- in a menu only a leaf counts as content: a leaf two levels down opens the menu, and a submenu
  row whose panels all draw greyed stays live.

The panels are real ``@panel`` classes in a library's folder, scanned by
``PanelRegistry.add_folder`` (the ``panel_library`` fixture), and drawn on a page through
``render_panel`` as a host draws them, for a real session's context.
"""

from __future__ import annotations

from typing import Any

import pytest
from nicegui import ui

from haywire.ui.elements.flyout import open_flyout_group
from haywire.ui.panel.host_rendering import counting_leaves, render_panel
from haywire.ui.panel.layout import PanelLayout
from tests.ui.panel.on_form import Form, draw_form
from tests.ui.panel.on_panels import LIBRARY_PRELUDE, PanelLibrary, drawn

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


def _errors(form: Form) -> list[ui.label]:
    """The inline errors drawn in the form, by the class ``hui.error_label`` gives them."""
    return [
        el for el in form.box.descendants() if isinstance(el, ui.label) and "hw-text-danger" in el.classes
    ]


async def _mount(
    user: Any, ctx: Any, lib: PanelLibrary, host: str, *, actions: object | None = None
) -> Form:
    """Draw the library's panel ``host`` (of module ``panels``) on a page, as a host draws a panel."""
    host_cls = lib.panel("panels", host)
    return await draw_form(
        user,
        lambda: render_panel(
            host_cls, ctx, PanelLayout(ui.column()), actions_host=actions, registry=lib.registry
        ),
    )


_GUARDS = (
    LIBRARY_PRELUDE
    + '''
@runtime_checkable
class Memberless(Protocol):
    """No members: every object satisfies it, None included."""


@runtime_checkable
class NeedsVerb(Protocol):
    def required_verb(self) -> None: ...


class Outer(Surface):
    id = surface_id("outer")
    provides = Memberless


class Undeclared(Surface):
    id = surface_id("undeclared")


class Piped(Surface):
    id = surface_id("piped")
    provides = Memberless


class Verbs(Surface):
    id = surface_id("verbs")
    provides = NeedsVerb


class NotNow(Surface):
    id = surface_id("not_now")

    @classmethod
    def poll(cls, ctx):
        return False


class Broken(Surface):
    id = surface_id("broken")

    @classmethod
    def poll(cls, ctx):
        raise RuntimeError("the surface's poll fails")


class Recursive(Surface):
    id = surface_id("recursive")


class GoodHost:
    def required_verb(self) -> None: ...


def _target(surface, name):
    """A leaf on ``surface`` that marks ``name`` and the kind of host it received."""

    @panel(surface=surface, label=name, registry_id=name)
    class Target(BasePanel):
        def draw(self, ctx, layout):
            with layout:
                mark(f"{name}:{type(self.actions).__name__}")

    Target.__name__ = Target.__qualname__ = name
    return Target


Ghost = _target(Undeclared, "Ghost")
Reader = _target(Piped, "Reader")
VerbUser = _target(Verbs, "VerbUser")
Unseen = _target(NotNow, "Unseen")
Unreached = _target(Broken, "Unreached")


@panel(surface=Outer, label="Sneaky")
class Sneaky(BasePanel):
    """Declares no hosts=, and renders one anyway."""

    def draw(self, ctx, layout):
        with layout:
            self.render_surface(Undeclared, ctx)


@panel(surface=Outer, hosts=(Piped,), label="Pipe")
class Pipe(BasePanel):
    def draw(self, ctx, layout):
        with layout:
            self.render_surface(Piped, ctx)


@panel(surface=Outer, hosts=(Piped,), label="PipeTwice")
class PipeTwice(BasePanel):
    def draw(self, ctx, layout):
        with layout:
            self.render_surface(Piped, ctx)
            self.render_surface(Piped, ctx)


@panel(surface=Outer, hosts=(Verbs,), label="NoVerbs")
class NoVerbs(BasePanel):
    def draw(self, ctx, layout):
        with layout:
            self.render_surface(Verbs, ctx)


@panel(surface=Outer, hosts=(Verbs,), label="OwnVerbs")
class OwnVerbs(BasePanel):
    def draw(self, ctx, layout):
        with layout:
            self.render_surface(Verbs, ctx, actions=GoodHost())


@panel(surface=Outer, hosts=(NotNow,), label="Gated")
class Gated(BasePanel):
    def draw(self, ctx, layout):
        with layout:
            self.render_surface(NotNow, ctx)


@panel(surface=Outer, hosts=(Broken,), label="BrokenGate")
class BrokenGate(BasePanel):
    def draw(self, ctx, layout):
        with layout:
            self.render_surface(Broken, ctx)


@panel(surface=Recursive, hosts=(Recursive,), label="Again")
class Again(BasePanel):
    def draw(self, ctx, layout):
        with layout:
            mark("Again")
            self.render_surface(Recursive, ctx)
'''
)


@pytest.fixture
def guards(panel_library: Any) -> PanelLibrary:
    """The library of the guard tests: one hosting panel per guard, and the leaves they host."""
    return panel_library({"panels": _GUARDS})


# =============================================================================
# The guards
# =============================================================================


async def test_a_surface_the_panel_does_not_host_draws_an_error_not_its_panels(user, ctx, guards):
    """The registry reads ``hosts=`` for the redraw union; drawing outside it would make that tree a lie."""
    form = await _mount(user, ctx, guards, "Sneaky")

    assert drawn(form.box) == []
    assert len(_errors(form)) == 1


async def test_a_surface_that_draws_itself_stops_one_level_down_with_an_error(user, ctx, guards):
    """The outer mount opens the surface once; its own nested call closes the cycle and is refused."""
    form = await _mount(user, ctx, guards, "Again")

    assert drawn(form.box) == ["Again", "Again"]
    assert len(_errors(form)) == 1


async def test_a_surface_drawn_twice_side_by_side_draws_both_times(user, ctx, guards):
    """The render path holds the surfaces being drawn, not those drawn before: a surface left on it
    would refuse its next sibling as a cycle.
    """
    form = await _mount(user, ctx, guards, "PipeTwice")

    assert drawn(form.box) == ["Reader:NoneType", "Reader:NoneType"]
    assert _errors(form) == []


@pytest.mark.parametrize("host", ["Gated", "BrokenGate"], ids=["polls false", "poll raises"])
async def test_a_hosted_surface_that_does_not_apply_draws_nothing_and_no_error(user, ctx, guards, host):
    """A surface's ``poll()`` that raises counts as false, as a panel's does."""
    form = await _mount(user, ctx, guards, host)

    assert drawn(form.box) == []
    assert _errors(form) == []


async def test_the_nested_panels_receive_the_host_the_hosting_panel_received(user, ctx, guards):
    """Piped, never inferred: the pipe satisfies a member-less ``provides`` too, and is still not chosen."""
    outer_host = guards.module("panels").GoodHost()

    form = await _mount(user, ctx, guards, "Pipe", actions=outer_host)

    assert drawn(form.box) == ["Reader:GoodHost"]


async def test_a_host_that_does_not_provide_the_surfaces_verbs_draws_an_error_not_its_panels(
    user, ctx, guards
):
    """``NoVerbs`` received no host, and ``None`` has no ``required_verb``."""
    form = await _mount(user, ctx, guards, "NoVerbs")

    assert drawn(form.box) == []
    assert len(_errors(form)) == 1


async def test_a_host_passed_as_actions_that_provides_the_verbs_draws_the_panels(user, ctx, guards):
    form = await _mount(user, ctx, guards, "OwnVerbs")

    assert drawn(form.box) == ["VerbUser:GoodHost"]
    assert _errors(form) == []


# =============================================================================
# What counts as content in a menu
# =============================================================================

_TWO_LEVELS = (
    LIBRARY_PRELUDE
    + """
class Root(Surface):
    id = surface_id("root")


class LevelOne(Surface):
    id = surface_id("level_one")


class LevelTwo(Surface):
    id = surface_id("level_two")


@panel(surface=Root, hosts=(LevelOne,), label="Level0Host")
class Level0Host(BasePanel):
    def draw(self, ctx, layout):
        with layout:
            self.render_surface(LevelOne, ctx)


@panel(surface=LevelOne, hosts=(LevelTwo,), label="Level1Host")
class Level1Host(BasePanel):
    def draw(self, ctx, layout):
        with layout:
            self.render_surface(LevelTwo, ctx)


@panel(surface=LevelTwo, label="Leaf")
class Leaf(BasePanel):
    def draw(self, ctx, layout):
        with layout:
            mark("Leaf")
"""
)


async def test_a_leaf_two_levels_down_counts_as_content(user, ctx, panel_library):
    """A context menu opens when the leaf count of its box is above zero; layout panels count for nothing.

    The counterpart of ``test_a_tree_that_draws_nothing_deletes_the_popup``
    (``tests/ui/test_canvas_handlers/test_session_context_menu_provider.py``).
    """
    lib = panel_library({"panels": _TWO_LEVELS})
    counted: list[int] = []

    def draw() -> None:
        with counting_leaves() as leaves:
            render_panel(
                lib.panel("panels", "Level0Host"), ctx, PanelLayout(ui.column()), registry=lib.registry
            )
            counted.append(leaves())

    form = await draw_form(user, draw)

    assert drawn(form.box) == ["Leaf"]
    assert counted == [1]


_ALL_GREYED = (
    LIBRARY_PRELUDE
    + """
class Menu(Surface):
    id = surface_id("menu")


class Body(Surface):
    id = surface_id("body")


@panel(surface=Menu, hosts=(Body,), label="RowHost")
class RowHost(BasePanel):
    def draw(self, ctx, layout):
        with layout:
            with hui.submenu_row("Parent"):
                self.render_surface(Body, ctx)


@panel(surface=Body, label="Unavailable")
class Unavailable(BasePanel):
    @classmethod
    def poll(cls, ctx):
        return False

    def draw(self, ctx, layout):
        with layout:
            mark("Unavailable")

    def draw_disabled(self, ctx, layout):
        with layout:
            mark("Unavailable:disabled")
            hui.menu_row("Unavailable", enabled=False)
"""
)


async def test_a_submenu_row_whose_panels_all_draw_greyed_stays_live(user, ctx, panel_library):
    """A greyed command still drew: the row reads the leaf counter ``render_panel`` bumps (ADR 0029).

    A counter wired to ``poll()`` instead of to what drew would grey the parent, and hide that
    the submenu holds an unavailable command.
    """
    lib = panel_library({"panels": _ALL_GREYED})

    def draw() -> None:
        with open_flyout_group():
            render_panel(
                lib.panel("panels", "RowHost"), ctx, PanelLayout(ui.column()), registry=lib.registry
            )

    form = await draw_form(user, draw)
    rows = [el for el in form.box.descendants() if "hw-menu-row" in el.classes]

    assert drawn(form.box) == ["Unavailable:disabled"]
    assert len(rows) == 2  # the parent, then the greyed row inside its body
    parent, inner = rows
    assert "hw-disabled" in inner.classes  # the greyed look, the design guide's §8
    assert "hw-disabled" not in parent.classes
