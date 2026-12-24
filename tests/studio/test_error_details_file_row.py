"""An error that names a file offers its File row in the details popup, with or without its source (#577).

The Errors editor's right-click menu opens the details popup. Its File row carries the buttons
that open the file: in an external editor, and in the studio's code editor. The code editor needs
admin, so below admin the row offers no way into the studio (``docs/guides/security.md`` §9, #657).

The errors are recorded in the process's real error ledger and deleted after the test; the
Errors editor is the one in the info slot of the studio's real shell (``real_shell.py``).
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from nicegui import ui
from nicegui.testing.user_interaction import UserInteraction

from haybale_studio.editors.code_editor import CodeEditor
from haybale_studio.editors.errors_editor import ErrorsEditor
from haywire.api.workbench import hui
from haywire.core.access import AccessTier
from haywire.core.errors.haywire_exception import HaywireException
from haywire.core.errors.ledger import get_error_ledger
from haywire.core.signals import Reveal
from haywire.ui.components.popup.popup import Popup
from haywire.ui.editor.identity import SlotName
from tests.studio.real_shell import binding, shown_in, shown_panel, tabs_in
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


@pytest.fixture
def logged() -> Iterator[Callable[..., HaywireException]]:
    """Record an error naming a file, with no source around it: ``logged(path, line_number)``; deleted after.

    Each has a message of its own, so the ledger merges it with no other.
    """
    recorded: list[HaywireException] = []

    def record(path: Any, line_number: int | None) -> HaywireException:
        error = HaywireException.create(f"failed {uuid.uuid4().hex}")
        error.enrich(filename=str(path), line_number=line_number)
        get_error_ledger().record(error)
        recorded.append(error)
        return error

    yield record
    for error in recorded:
        get_error_ledger().delete(error.ledger_seq)


def _click(user: Any, element: Any) -> None:
    UserInteraction(user, {element}, None).click()


async def _show_details(user: Any, studio: Any, open_shell: Any, error: HaywireException) -> None:
    """Open the studio, bring its Errors editor into view and open ``error``'s details popup."""
    await open_shell()
    with user:
        studio.session.publish(Reveal(editor=ErrorsEditor))
    assert await eventually(lambda: shown_in(user, SlotName.INFO) == binding(ErrorsEditor))
    panel = shown_panel(user, SlotName.INFO)
    (row,) = [
        el
        for el in panel.descendants()
        if isinstance(el, ui.row)
        and any(isinstance(c, ui.label) and c.text == error.message for c in el.descendants())
    ]
    (menu,) = [el for el in row.descendants() if isinstance(el, ui.context_menu)]
    # Show details is the menu's first item (CS-V6: not found by its words).
    show_details, *_rest = [el for el in menu.descendants() if isinstance(el, ui.menu_item)]
    _click(user, show_details)


def _popup_buttons(user: Any, icon: str) -> list[Any]:
    """The open details popup's buttons showing ``icon``."""
    (popup,) = [el for el in user.client.elements.values() if isinstance(el, Popup) and el.is_open]
    return [el for el in popup.descendants() if isinstance(el, ui.button) and el.props.get("icon") == icon]


@pytest.mark.parametrize("line_number", [1, None], ids=["with-line", "without-line"])
async def test_from_admin_the_file_row_opens_the_file_in_the_studio_without_its_source(
    studio_user, studio, open_shell, logged, tier, tmp_path, line_number
):
    path = tmp_path / "thing.py"
    path.write_text("x = 1\n", encoding="utf-8")
    error = logged(path, line_number)
    tier(AccessTier.ADMIN)
    await _show_details(studio_user, studio, open_shell, error)

    # The File row's "Open in Studio" is the popup's one button with the source icon.
    (open_in_studio,) = _popup_buttons(studio_user, hui.icon.node_source)
    _click(studio_user, open_in_studio)

    assert await eventually(lambda: tabs_in(studio_user, SlotName.EDIT) == [binding(CodeEditor, str(path))])


async def test_below_admin_the_file_row_offers_no_way_into_the_studio(
    studio_user, studio, open_shell, logged, tier, tmp_path
):
    path = tmp_path / "thing.py"
    path.write_text("x = 1\n", encoding="utf-8")
    error = logged(path, 1)
    tier(AccessTier.EDIT)

    await _show_details(studio_user, studio, open_shell, error)

    # The error has no traceback, so the File row holds the popup's one external-editor button.
    assert len(_popup_buttons(studio_user, hui.icon.open_external)) == 1, "the popup shows the File row"
    assert _popup_buttons(studio_user, hui.icon.node_source) == []
