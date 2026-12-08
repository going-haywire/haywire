"""``hui.dropdown`` — the vertically-anchored, click-opened sibling of ``hui.flyout``.

What differs from a flyout is exactly three things, and each one is load-bearing
for content (as opposed to commands): it opens above or below (never beside,
and placed by two independent axes — ``align`` and ``direction``), on click, and
it never sets ``auto-close`` — measured in a browser, ``auto-close`` dismisses a
menu on any click inside it, so the first click into a field would shut the
panel. What is *shared* — the sibling group, cascade-close, the retroactive
greying of an empty body — is inherited from ``FlyoutIcon`` and pinned here too,
because sharing it is the reason the dropdown is a subclass rather than a copy.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator

import pytest
from nicegui import ui
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from haywire.ui import elements as hui
from haywire.ui.elements.flyout import (
    DropdownIcon,
    _leaves_drawn,
    open_flyout_group,
)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def user() -> AsyncGenerator[User, None]:
    async with user_simulation() as u:
        yield u


@pytest.mark.unit
@pytest.mark.anyio
async def test_popups_spawned_inside_a_dropdown_are_lifted_above_it(user: User) -> None:
    """A select's option list and a colour picker are Quasar portals of their
    own at z-6000 — behind the dropdown that spawned them. They teleport to
    <body>, so no CSS rule can reach them; the dropdown stamps the lift on its
    whole body instead of asking content to opt in (content is usually built by
    the widget factory, where no caller could pass a flag).
    """
    captured: dict[str, object] = {}

    @ui.page("/")
    def page() -> None:
        with open_flyout_group():
            with hui.dropdown("tune"):
                captured["select"] = ui.select(["a", "b"])
                captured["picker"] = ui.menu()  # what a colour picker is
                _leaves_drawn.set(_leaves_drawn.get() + 1)

    await user.open("/")

    select: ui.select = captured["select"]  # type: ignore[assignment]
    picker: ui.menu = captured["picker"]  # type: ignore[assignment]
    assert "z-index" in str(select._props.get("popup-content-style", ""))
    assert "z-index" in picker._style


@pytest.mark.unit
@pytest.mark.anyio
async def test_a_flyout_does_not_lift_nested_popups(user: User) -> None:
    """The lift is the dropdown's bargain only. A command flyout holds menu
    rows, and lifting there would let a panel's dropdown escape to <body> and
    float above overlays it should sit under (design-guide.md §2.9).
    """
    captured: dict[str, object] = {}

    @ui.page("/")
    def page() -> None:
        with open_flyout_group():
            with hui.flyout("more_horiz"):
                captured["select"] = ui.select(["a", "b"])
                _leaves_drawn.set(_leaves_drawn.get() + 1)

    await user.open("/")

    select: ui.select = captured["select"]  # type: ignore[assignment]
    assert "popup-content-style" not in select._props


@pytest.mark.unit
@pytest.mark.anyio
async def test_a_closing_dropdown_in_a_toolbar_is_the_menu_root(user: User) -> None:
    """With no menu root around it, a command row inside closes the dropdown."""
    captured: dict[str, object] = {}

    @ui.page("/")
    def page() -> None:
        with open_flyout_group():
            with hui.dropdown("more_horiz", closes=True) as drop:
                hui.menu_row("Copy", on_click=lambda: None).mark("row")
                _leaves_drawn.set(_leaves_drawn.get() + 1)
        captured["drop"] = drop

    await user.open("/")
    drop: DropdownIcon = captured["drop"]  # type: ignore[assignment]
    drop._menu.open()
    user.find(marker="row").click()

    assert drop._menu.value is False


@pytest.mark.unit
@pytest.mark.anyio
async def test_a_closing_dropdown_inside_a_menu_defers_to_the_outer_root(user: User) -> None:
    """A command closes the whole menu, not just the dropdown it sits in."""
    calls: list[str] = []

    @ui.page("/")
    def page() -> None:
        with open_flyout_group(dismiss=lambda: calls.append("dismiss")):
            with hui.dropdown("more_horiz", closes=True):
                hui.menu_row("Reset", on_click=lambda: calls.append("reset")).mark("row")
                _leaves_drawn.set(_leaves_drawn.get() + 1)

    await user.open("/")
    user.find(marker="row").click()

    assert calls == ["reset", "dismiss"]


@pytest.mark.unit
@pytest.mark.anyio
async def test_a_default_dropdown_closes_nothing(user: User) -> None:
    """A click into a field panel, buttons included, leaves every menu up."""
    calls: list[str] = []
    captured: dict[str, object] = {}

    @ui.page("/")
    def page() -> None:
        with open_flyout_group(dismiss=lambda: calls.append("dismiss")):
            with hui.dropdown("tune") as drop:
                hui.icon_action("refresh", on_click=lambda: calls.append("refresh")).mark("b")
                _leaves_drawn.set(_leaves_drawn.get() + 1)
        captured["drop"] = drop

    await user.open("/")
    drop: DropdownIcon = captured["drop"]  # type: ignore[assignment]
    drop._menu.open()
    user.find(marker="b").click()

    assert calls == ["refresh"]
    assert drop._menu.value is True
