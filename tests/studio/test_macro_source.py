"""A macro's "Open source" shows its ``.hwm`` file in the component source viewer (#577).

The Library Overview's macros tab offers "Open source" on each macro, as it does on a node; the
button calls ``open_component_source`` with the macro's registry key. The viewer is the one in the
context slot of the studio's real shell (``real_shell.py``); the macro is the one the example
library ships.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from nicegui import ui

import haybale_example
from haybale_studio.editors.component_source_editor import ComponentSourceEditor
from haybale_studio.editors.error_navigation import open_component_source
from haywire.ui.editor.identity import SlotName
from tests.studio.real_shell import binding, shown_in, shown_panel
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

MACRO = "haybale-example:macro:NewMacroGroup"
MACRO_FILE = Path(haybale_example.__file__).parent / "macros" / "NewMacroGroup.hwm"


def _shown_source(user: Any) -> list[str]:
    """The text of each code view the context slot shows."""
    return [
        el.value for el in shown_panel(user, SlotName.CONTEXT).descendants() if isinstance(el, ui.codemirror)
    ]


async def test_open_source_on_a_macro_shows_its_hwm_file(studio_user, studio, open_shell):
    await open_shell()

    with studio_user:
        open_component_source(MACRO, studio.session.context)

    assert await eventually(
        lambda: shown_in(studio_user, SlotName.CONTEXT) == binding(ComponentSourceEditor)
    )
    assert await eventually(lambda: _shown_source(studio_user) == [MACRO_FILE.read_text(encoding="utf-8")])
