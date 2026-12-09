"""The buttons that close a dialog, found by where they sit rather than by their words (CS-V6).

Every Haywire dialog ends in ``hui.action_row``: the button that acts last, the one that
dismisses just before it (``hui.dialog_actions``, ``confirm_modal``); a dialog may put a
third button at the row's far left (the volume dialog's Delete). These helpers find that row
in the open dialog and click by position, so a button can be renamed without a test
noticing.
"""

from __future__ import annotations

from nicegui import ui
from nicegui.testing import User
from nicegui.testing.user_interaction import UserInteraction

from haywire.ui.components.popup.popup import Popup
from tests.ui.user_wait import eventually


def _is_open(element: ui.element) -> bool:
    if isinstance(element, Popup):
        return element._is_open
    if isinstance(element, ui.dialog):
        return bool(element.value)
    return False


def _action_row(user: User) -> list[ui.button]:
    """The buttons of the open dialog's last row, in the order they were drawn; empty if none is open."""
    client = user.client
    assert client is not None, "the user has opened no page"
    buttons = [
        b
        for b in client.layout.descendants()
        if isinstance(b, ui.button) and any(_is_open(a) for a in b.ancestors())
    ]
    if not buttons:
        return []
    row = _row_of(max(buttons, key=lambda b: b.id))
    return sorted((b for b in buttons if _row_of(b) is row), key=lambda b: b.id)


def _row_of(button: ui.button) -> ui.element | None:
    slot = button.parent_slot
    return slot.parent if slot is not None else None


async def _click(user: User, index: int) -> None:
    assert await eventually(lambda: len(_action_row(user)) >= 2), "no open dialog with an action row"
    UserInteraction(user, {_action_row(user)[index]}, None).click()


async def confirm(user: User) -> None:
    """Click the open dialog's acting button: the last in its action row."""
    await _click(user, -1)


async def dismiss(user: User) -> None:
    """Click the open dialog's dismissing button: the one just before the acting one."""
    await _click(user, -2)
