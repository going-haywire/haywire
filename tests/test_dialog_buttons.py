"""The NiceGUI tests' dialog buttons (``tests/ui/dialog_buttons.py``): ``confirm`` clicks the row's last.

A dialog drawn on a page under NiceGUI's user simulation ends in ``hui.action_row``, as every
Haywire dialog does; its buttons record which one was clicked. The expected buttons come from
the helper's docstring: the acting button is the last of the action row, and the row is the
one ``hui.action_row`` draws, wherever the dialog's other buttons sit (#754).
"""

from __future__ import annotations

from collections.abc import AsyncGenerator, Callable

import pytest
from nicegui import ui
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from haywire.ui import elements as hui
from tests.graph_editor.real_editor import discard_pages
from tests.ui.dialog_buttons import confirm
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.unit, pytest.mark.anyio]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def user() -> AsyncGenerator[User, None]:
    """A simulated user, who opens the page the dialog is drawn on; the pages go with the test."""
    async with user_simulation() as u:
        yield u
        discard_pages()


def _recorder(clicked: list[str], name: str) -> Callable[[], None]:
    return lambda: clicked.append(name)


async def test_confirm_clicks_the_one_button_of_a_one_button_dialog(user: User):
    """An info dialog's OK is its acting button, alone in its row."""
    clicked: list[str] = []

    @ui.page("/")
    def page() -> None:
        with ui.dialog(value=True), hui.dialog_card():
            ui.label("Saved.")
            with hui.action_row():
                ui.button("OK", on_click=_recorder(clicked, "ok"))

    await user.open("/")
    await confirm(user)

    assert await eventually(lambda: clicked), "a button is clicked"
    assert clicked == ["ok"]


async def test_confirm_clicks_the_action_row_after_the_body_is_redrawn(user: User):
    """A body redrawn after its action row holds buttons newer than the row's; the row's is clicked."""
    clicked: list[str] = []

    @ui.page("/")
    def page() -> None:
        with ui.dialog(value=True), hui.dialog_card():
            body = ui.column()
            with hui.action_row():
                ui.button("Cancel", on_click=_recorder(clicked, "cancel"))
                ui.button("OK", on_click=_recorder(clicked, "ok"))
            with body:
                ui.button("Browse", on_click=_recorder(clicked, "browse"))
                ui.button("Clear", on_click=_recorder(clicked, "clear"))

    await user.open("/")
    await confirm(user)

    assert await eventually(lambda: clicked), "a button is clicked"
    assert clicked == ["ok"]
