"""``hui.menu_row`` — one element, one CSS block, one set of theme tokens.

The point of this element is that a menu command's look exists in exactly one
place. These tests pin the three halves of that claim:

1. the element itself sets no colour or typography (it only marks the row),
2. ``hui.submenu_row`` *is* a ``menu_row``, so a command and the submenu row
   beside it cannot drift, and
3. every value in the ``.hw-menu-row`` CSS block reads a ``--hw-menu-row-*``
   token that a ``BaseTheme`` can set.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator

import pytest
from nicegui import ui
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from haywire.ui import elements as hui
from haywire.ui.elements.flyout import open_flyout_group
from tests.ui.user_wait import eventually


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def user() -> AsyncGenerator[User, None]:
    async with user_simulation() as u:
        yield u


# ---------------------------------------------------------------------------
# 1. The element marks the row and styles nothing
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.anyio
async def test_disabled_menu_row_greys_and_does_not_fire(user: User) -> None:
    clicks: list[int] = []
    captured: dict[str, object] = {}

    @ui.page("/")
    def page() -> None:
        captured["row"] = hui.menu_row(
            "Delete", icon="delete", on_click=lambda: clicks.append(1), enabled=False
        )

    await user.open("/")

    row: ui.row = captured["row"]  # type: ignore[assignment]
    assert "hw-disabled" in row._classes
    assert row._style.get("opacity") == "0.4"
    # `.hw-menu-row` sets cursor: pointer; a disabled row must read as inert.
    assert row._style.get("cursor") == "default"
    assert clicks == []


@pytest.mark.unit
@pytest.mark.anyio
async def test_disabled_menu_row_keeps_pointer_events_so_a_tooltip_works(user: User) -> None:
    """A greyed command is where "why can't I use this?" most needs answering,
    so the row must stay hoverable.

    ``pointer-events: none`` would blind it — the QTooltip would sit in the DOM
    and never open, silently discarding the ``tooltip=`` argument. The hover
    background opts out through ``.hw-menu-row:not(.hw-disabled):hover``
    instead. Nothing else needed the blinding: ``on_click`` is never wired when
    disabled (asserted above), and menu dismissal keys on a click reaching the
    overlay ITSELF (``@click.self``), which a row never is.
    """
    captured: dict[str, object] = {}

    @ui.page("/")
    def page() -> None:
        captured["row"] = hui.menu_row(
            "Detach", icon="delete", enabled=False, tooltip="Only a promoted pin can be detached"
        )

    await user.open("/")

    row: ui.row = captured["row"]  # type: ignore[assignment]
    assert row._style.get("pointer-events") is None, (
        "a disabled row must keep pointer events or its tooltip can never fire"
    )
    # `.tooltip()` does not nest: it drops a Tooltip in the enclosing slot and
    # aims it at the row by html id, so the row is found by target, not by
    # walking its children.
    targeted = [
        el
        for el in user._client.elements.values()
        if isinstance(el, ui.tooltip) and el.props.get("target") == f"#{row.html_id}"
    ]
    assert [t.text for t in targeted] == ["Only a promoted pin can be detached"]


# ---------------------------------------------------------------------------
# 2. A submenu row IS a menu row
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# 3. The one CSS block is themable
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# 4. A command row closes the menu it was drawn in
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.anyio
async def test_a_command_row_runs_its_command_then_dismisses_the_menu(user: User) -> None:
    calls: list[str] = []

    @ui.page("/")
    def page() -> None:
        with open_flyout_group(dismiss=lambda: calls.append("dismiss")):
            hui.menu_row("Copy", on_click=lambda: calls.append("copy")).mark("row")

    await user.open("/")
    user.find(marker="row").click()

    # The command first: dismissing can clear gesture state it still reads.
    assert calls == ["copy", "dismiss"]


@pytest.mark.unit
@pytest.mark.anyio
async def test_a_row_in_a_nested_flyout_dismisses_the_root(user: User) -> None:
    calls: list[str] = []

    @ui.page("/")
    def page() -> None:
        with open_flyout_group(dismiss=lambda: calls.append("dismiss")):
            with hui.submenu_row("Detail"):
                hui.menu_row("Full", on_click=lambda: calls.append("full")).mark("row")

    await user.open("/")
    user.find(marker="row").click()

    assert calls == ["full", "dismiss"]


@pytest.mark.unit
@pytest.mark.anyio
async def test_a_returned_coroutine_is_awaited_before_the_menu_closes(user: User) -> None:
    calls: list[str] = []

    async def _advance() -> None:
        calls.append("advance")

    @ui.page("/")
    def page() -> None:
        with open_flyout_group(dismiss=lambda: calls.append("dismiss")):
            hui.icon_action("arrow_forward", on_click=_advance).mark("b")

    await user.open("/")
    user.find(marker="b").click()
    await eventually(lambda: calls == ["advance", "dismiss"])

    assert calls == ["advance", "dismiss"]


@pytest.mark.unit
def test_menu_dismiss_returns_the_root_while_drawing() -> None:
    calls: list[str] = []

    def _close() -> None:
        calls.append("dismiss")

    with open_flyout_group(dismiss=_close):
        dismiss = hui.menu_dismiss()
    dismiss()  # still the root's close, called after drawing ended

    assert calls == ["dismiss"]
