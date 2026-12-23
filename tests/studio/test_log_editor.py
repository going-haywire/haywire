"""The Log editor shows the records logged after it opens, wherever it was opened from.

The editor flushes what it gathers into its log on a timer. Opened from a menu, the element
current when it draws is the menu's, which closes after the click: a timer made there would die
with it and the log would stay empty.

The studio's real shell (``real_shell.py``) holds the Log editor in its info slot; it is opened
by a reveal published from inside an element that is deleted after, as a menu is.
"""

from __future__ import annotations

import logging
from typing import Any

import pytest
from nicegui import ui

from haybale_studio.editors.log_editor import LogEditor
from haywire.core.signals import Reveal
from tests.studio.real_shell import binding, shown_in, shown_panel
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


def _lines(user: Any) -> list[str]:
    """The lines the Log editor's log shows."""
    panel = shown_panel(user, LogEditor.class_identity.default_slot)
    assert panel is not None
    (log,) = [el for el in panel.descendants() if isinstance(el, ui.log)]
    return [child.text for child in log.default_slot.children if hasattr(child, "text")]


async def test_a_record_logged_after_the_editor_opens_from_a_menu_reaches_it(
    studio_user, studio, open_shell
) -> None:
    await open_shell()
    with studio_user:
        with ui.row() as menu:
            studio.session.publish(Reveal(editor=LogEditor))
        menu.delete()
    assert shown_in(studio_user, LogEditor.class_identity.default_slot) == binding(LogEditor)

    logging.getLogger("tests.log_editor").warning("a record for the panel")

    assert await eventually(
        lambda: any("a record for the panel" in line for line in _lines(studio_user)), timeout_s=10
    )
