"""The buttons that close a dialog, found by where they sit rather than by their words (CS-V6).

Every Haywire dialog ends in ``hui.action_row``, a row marked with the class ``hw-action-row``:
the button that acts last, the one that dismisses just before it (``hui.dialog_actions``,
``confirm_modal``); a dialog may put a third button at the row's far left (the volume dialog's
Delete), and an info dialog has its one button alone. These helpers find that row in the open
dialog and click by position, so a button can be renamed without a test noticing.
"""

from __future__ import annotations

from nicegui import ui
from nicegui.testing import User
from nicegui.testing.user_interaction import UserInteraction

from haywire.ui.components.popup.popup import Popup
from tests.ui.user_wait import eventually

_ACTION_ROW = "hw-action-row"


def _is_open(element: ui.element) -> bool:
    if isinstance(element, Popup):
        return element.is_open
    if isinstance(element, ui.dialog):
        return bool(element.value)
    return False


def _shown(element: ui.element) -> bool:
    return element.visible and all(a.visible for a in element.ancestors())


def _action_row(user: User) -> list[ui.button] | None:
    """The shown buttons of the newest shown action row in an open dialog, left to right, or ``None``."""
    client = user.client
    assert client is not None, "the user has opened no page"
    rows = [
        r
        for r in client.layout.descendants()
        if _ACTION_ROW in r.classes and _shown(r) and any(_is_open(a) for a in r.ancestors())
    ]
    if not rows:
        return None
    row = max(rows, key=lambda r: r.id)
    return [b for b in row.default_slot.children if isinstance(b, ui.button) and b.visible]


async def _click(user: User, index: int, needs: int) -> None:
    """Click the button at *index* of the open dialog's action row, once it has *needs* buttons.

    ``UserInteraction`` is built by hand: NiceGUI has no public way to click one element a test
    already holds, only those ``user.find`` selects by kind, marker or content.
    """
    ready = await eventually(lambda: len(_action_row(user) or []) >= needs)
    buttons = _action_row(user)
    assert buttons is not None, f"no open dialog has an action row (hui.action_row, class {_ACTION_ROW})"
    assert ready, f"the open dialog's action row has {len(buttons)} button(s), {needs} wanted"
    UserInteraction(user, {buttons[index]}, None).click()


async def confirm(user: User) -> None:
    """Click the open dialog's acting button: the last in its action row, alone or not."""
    await _click(user, -1, needs=1)


async def dismiss(user: User) -> None:
    """Click the open dialog's dismissing button: the one just before the acting one."""
    await _click(user, -2, needs=2)
