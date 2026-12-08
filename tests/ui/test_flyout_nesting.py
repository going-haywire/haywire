"""Tests for the nesting primitive Stage 0 of ADR-0029 (Surface model) builds.

``hui.submenu_row`` / ``hui.flyout`` extend ``flyout.py``'s existing hover-open,
sibling-close, cascade-close mechanics (proven for ``flyout_category`` /
``NodeMenuBuilder``) to callers that are mutually blind and can't thread a
shared ``siblings`` list themselves — Surface-model panels, eventually, but
this module has no real panels yet, so tests simulate a panel's ``draw()``/
``draw_disabled()`` with a plain counter (``_leaves_drawn``), per the plan.

See ``tests/ui/test_nested_render_mechanics.py`` for the sibling framework-proof
tests this module follows the same verification style as (introspect real
NiceGUI state — ``_render_markdown()``, ``_classes``, ``_style``,
``_is_canceled`` — never just assert a docstring's claim).
"""

from __future__ import annotations

from collections.abc import AsyncGenerator

import pytest
from nicegui import ui
from nicegui.testing import User
from nicegui.testing.user_interaction import UserInteraction
from nicegui.testing.user_simulation import user_simulation

from haywire.ui import elements as hui
from haywire.ui.elements.flyout import (
    SubmenuRow,
    _leaves_drawn,
    open_flyout_group,
)
from tests.ui.user_wait import eventually


@pytest.fixture
def anyio_backend() -> str:
    """Run async tests on the asyncio backend."""
    return "asyncio"


@pytest.fixture
async def user() -> AsyncGenerator[User, None]:
    """A NiceGUI ``User`` simulator without the user_plugin's main_file requirement."""
    async with user_simulation() as u:
        yield u


def _hover(user: User, element: ui.element) -> None:
    """Fire ``mouseenter`` on exactly ``element`` (no ambiguous content lookup)."""
    UserInteraction(user, {element}, None).trigger("mouseenter")


def _is_open(row: SubmenuRow) -> bool:
    return row._menu is not None and row._menu.value is True


# ──────────────────────────────────────────────────────────────────────────────
# Both faces, standing alone
# ──────────────────────────────────────────────────────────────────────────────


@pytest.mark.unit
@pytest.mark.anyio
async def test_submenu_row_disabled_standing_alone_draws_no_flyout(user: User) -> None:
    """``enabled=False`` draws only the greyed anchor row — no flyout menu at all.

    This is the reason ``SubmenuRow`` must be a class, not a ``@contextmanager``
    generator: the disabled call is never entered (bare call, no ``with``), so a
    generator body would execute nothing and draw no row at all.
    """
    captured: dict[str, object] = {}

    @ui.page("/")
    def page() -> None:
        row = hui.submenu_row("Export", enabled=False)
        captured["row"] = row

    await user.open("/")

    row: SubmenuRow = captured["row"]  # type: ignore[assignment]
    assert row._menu is None, "a disabled row must not create a flyout menu"
    assert "hw-disabled" in row._row._classes
    assert row._row._style.get("opacity") == "0.4"
    # Keeps pointer events, unlike the RETROACTIVELY greyed anchor
    # (`test_empty_body_greys_the_anchor_retroactively`). The two disabled
    # states are not the same: there a flyout menu exists and blinding the row
    # is what stops it opening on hover, whereas here no menu was created at
    # all, so there is nothing to suppress — and keeping pointer events is
    # what lets a `tooltip=` explain why the row is greyed.
    assert row._row._style.get("pointer-events") is None

    # It really can't be entered — the disabled draw path never tries to.
    with pytest.raises(RuntimeError):
        row.__enter__()


# ──────────────────────────────────────────────────────────────────────────────
# Inside a Popup
# ──────────────────────────────────────────────────────────────────────────────


# ──────────────────────────────────────────────────────────────────────────────
# Two levels deep, two siblings per level
# ──────────────────────────────────────────────────────────────────────────────


@pytest.mark.unit
@pytest.mark.anyio
async def test_two_levels_two_siblings_opening_sibling_closes_the_other_subtree(user: User) -> None:
    """The sibling-group bug a per-panel group silently reintroduces.

    Root level has two rows (Image, Export). Each has a nested child level with
    two more rows. Opening Image's child (Filters) then opening Export at the
    root must close Image's *whole subtree*, including the still-open Filters
    flyout beneath it — proving cascade-close, not just same-level close.
    """
    captured: dict[str, object] = {}

    @ui.page("/")
    def page() -> None:
        with open_flyout_group():
            # SubmenuRow.__enter__ already pushes a fresh ambient group for its
            # own body -- a nested `open_flyout_group()` here would push a SECOND,
            # unread group and orphan Filters/Adjust from Image's `_child_flyouts`
            # (exactly the per-panel-group bug this test exists to catch).
            with hui.submenu_row("Image") as image_row:
                with hui.submenu_row("Filters") as filters_row:
                    ui.label("blur")
                    _leaves_drawn.set(_leaves_drawn.get() + 1)
                with hui.submenu_row("Adjust") as adjust_row:
                    ui.label("brightness")
                    _leaves_drawn.set(_leaves_drawn.get() + 1)
            with hui.submenu_row("Export") as export_row:
                ui.label("png")
                _leaves_drawn.set(_leaves_drawn.get() + 1)

        captured.update(
            image_row=image_row,
            filters_row=filters_row,
            adjust_row=adjust_row,
            export_row=export_row,
        )

    await user.open("/")

    image_row: SubmenuRow = captured["image_row"]  # type: ignore[assignment]
    filters_row: SubmenuRow = captured["filters_row"]  # type: ignore[assignment]
    export_row: SubmenuRow = captured["export_row"]  # type: ignore[assignment]
    assert image_row._menu is not None
    assert filters_row._menu is not None
    assert export_row._menu is not None

    # Open Image (root level) -> hover-delay elapses -> Image's flyout opens.
    _hover(user, image_row._row)
    await eventually(lambda: _is_open(image_row))
    assert image_row._menu.value is True

    # Inside Image's flyout, open Filters (child level).
    _hover(user, filters_row._row)
    await eventually(lambda: _is_open(filters_row))
    assert filters_row._menu.value is True

    # Now open Export at the ROOT level — a sibling of Image, not of Filters.
    _hover(user, export_row._row)
    await eventually(lambda: _is_open(export_row))
    assert export_row._menu.value is True

    # Image's whole subtree — Image itself AND its child Filters — must have
    # closed. A per-panel/per-row sibling group would leave Filters (and
    # therefore Image) open: two live paths from the root, the bug this exists
    # to prevent.
    assert image_row._menu.value is False, "opening a root sibling must close Image"
    assert filters_row._menu.value is False, "cascade-close must reach the grandchild flyout"

    # Image's own body drew NO direct leaf -- only two nested SubmenuRows
    # (Filters, Adjust). It must NOT have greyed itself retroactively: its
    # children existing at all counts as "something drew" at Image's level.
    # This is the container-of-only-nested-rows case a reviewer flagged as
    # silently unverified -- assert on it explicitly here.
    assert "hw-disabled" not in image_row._row._classes, (
        "a row whose body is only nested SubmenuRows (no direct leaf) must stay live"
    )
    assert image_row._row._style.get("opacity") is None
    assert image_row._row._style.get("pointer-events") is None


# ──────────────────────────────────────────────────────────────────────────────
# Eager-build, lazy-DOM
# ──────────────────────────────────────────────────────────────────────────────


# ──────────────────────────────────────────────────────────────────────────────
# Retroactive greying — the two-case distinction
# ──────────────────────────────────────────────────────────────────────────────


@pytest.mark.unit
@pytest.mark.anyio
async def test_empty_body_greys_the_anchor_retroactively(user: User) -> None:
    """Case 1: nothing drawn at all inside the body -> anchor greys itself after exit."""
    captured: dict[str, object] = {}

    @ui.page("/")
    def page() -> None:
        with open_flyout_group():
            with hui.submenu_row("Nothing Here") as row:
                pass  # no leaf drawn, counter never incremented
        captured["row"] = row

    await user.open("/")

    row: SubmenuRow = captured["row"]  # type: ignore[assignment]
    # No user could observe the row mid-construction -- greying happens only
    # after __exit__, once the body's emptiness is known.
    assert "hw-disabled" in row._row._classes
    assert row._row._style.get("opacity") == "0.4"
    assert row._row._style.get("pointer-events") == "none"


@pytest.mark.unit
@pytest.mark.anyio
async def test_body_with_only_disabled_children_does_not_grey_the_anchor(user: User) -> None:
    """Case 2: something drew, even in a disabled/greyed form -> anchor stays live.

    A "some content drew, but all of it chose the disabled form" body must NOT
    count as empty. Simulated here the way the brief specifies: a leaf that
    itself draws in a visually-disabled state still increments the shared
    counter, because it *did* draw something.
    """
    captured: dict[str, object] = {}

    @ui.page("/")
    def page() -> None:
        with open_flyout_group():
            with hui.submenu_row("Some Disabled Content") as row:
                # A leaf choosing its own disabled/greyed form -- still a draw.
                hui.submenu_row("Unavailable Item", enabled=False)
                _leaves_drawn.set(_leaves_drawn.get() + 1)
        captured["row"] = row

    await user.open("/")

    row: SubmenuRow = captured["row"]  # type: ignore[assignment]
    assert "hw-disabled" not in row._row._classes, "a row with disabled-but-present content must stay live"
    assert row._row._style.get("opacity") is None
    assert row._row._style.get("pointer-events") is None


@pytest.mark.unit
@pytest.mark.anyio
async def test_a_flyout_over_an_empty_body_at_the_popup_level_does_not_count_as_a_leaf(
    user: User,
) -> None:
    """A ``SubmenuRow``/``FlyoutIcon`` constructed directly in the POPUP's own
    top-level scope (``open_flyout_group()``, never nested inside another
    row's body) must NOT count toward the popup-emptiness leaf counter, even
    though the very same construction correctly DOES count toward an
    *enclosing row's* counter (the two tests directly above this one).

    This is the distinction ``_in_flyout_body`` exists for: a
    ``SubmenuRow``/``FlyoutIcon`` sitting in a host's top-level scope is
    architecturally a container, exactly the category ``render_panel``
    already excludes from the popup-emptiness count for hosting panels
    (``class_identity.hosts != ()`` at host_rendering.py). Without the
    distinction, a popup whose only content is one hosting panel drawing one
    currently-empty ``hui.flyout(...)`` would incorrectly read as non-empty
    and open around a single greyed, useless control -- exactly the shape of
    the real ``GraphMorePanel``/``GraphMoreActions`` before any panel is
    registered on that extension surface.

    ``counting_leaves()`` lives in ``haywire.ui.panel.host_rendering`` (the
    host-side reader of this same ``_leaves_drawn`` counter) -- imported
    locally here since this file otherwise has no reason to depend on the
    panel package.
    """
    from haywire.ui.panel.host_rendering import counting_leaves

    captured: dict[str, object] = {}

    @ui.page("/")
    def page() -> None:
        with counting_leaves() as leaves:
            with open_flyout_group():
                with hui.flyout("more_horiz", tooltip="More"):
                    pass  # nothing registered on the target surface: body is empty
            captured["leaves"] = leaves()

    await user.open("/")

    assert captured["leaves"] == 0, (
        "a FlyoutIcon sitting directly in the popup's own scope must not "
        "count as a leaf -- it is a container, like a hosting panel"
    )


@pytest.mark.anyio
async def test_a_flyout_over_a_drawn_body_at_the_popup_level_counts_once(user: User) -> None:
    """The other half of the rule above: an icon whose body drew content is
    content at the popup level, so a toolbar of hosting icons alone (an edge
    selection's Style and ⋯) still shows. It counts once, not once per leaf.
    """
    from haywire.ui.panel.host_rendering import counting_leaves

    captured: dict[str, object] = {}

    @ui.page("/")
    def page() -> None:
        with counting_leaves() as leaves:
            with open_flyout_group():
                with hui.dropdown("style", tooltip="Style"):
                    _leaves_drawn.set(_leaves_drawn.get() + 2)  # two leaves in the body
            captured["leaves"] = leaves()

    await user.open("/")

    assert captured["leaves"] == 1


# ──────────────────────────────────────────────────────────────────────────────
# Open delay
# ──────────────────────────────────────────────────────────────────────────────


@pytest.mark.unit
@pytest.mark.anyio
async def test_open_delay_pending_timer_is_torn_down_with_its_anchor(user: User) -> None:
    """The pending-open timer is parented to the anchor, not left dangling.

    Re-derives ``test_popup_discard_lifecycle``'s proof that ``delete()`` cancels
    a timer created inside the deleted subtree, for the pending-open timer
    specifically -- this is the guard against
    ``.insights/feedback_nicegui_async.md``'s "a ui.timer can outlive the slot it
    was created in" trap, since this timer is created from inside an event
    handler rather than during a normal draw.
    """
    captured: dict[str, object] = {}

    @ui.page("/")
    def page() -> None:
        with open_flyout_group():
            with hui.submenu_row("Image") as row:
                ui.label("leaf")
                _leaves_drawn.set(_leaves_drawn.get() + 1)
        captured["row"] = row

    await user.open("/")

    row: SubmenuRow = captured["row"]  # type: ignore[assignment]
    _hover(user, row._row)

    # Find the pending timer as a child of the anchor row (it is re-parented
    # there specifically so deleting the anchor tears the timer down with it).
    timers = [c for c in row._row.default_slot.children if isinstance(c, ui.timer)]
    assert len(timers) == 1, "expected exactly one pending open-timer parented to the anchor"
    timer = timers[0]
    assert timer._is_canceled is False

    row._row.delete()
    assert timer._is_canceled is True, "pending open-timer outlived the anchor it was created for"
