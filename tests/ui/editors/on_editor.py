"""An editor as its author meets it: a library's class, drawn by the studio's real shell (CS-V2, V3).

The editors are a library of the test's own, written and scanned as ``tests/ui/slots/on_slot.py``
writes and scans one (``EDITOR_PRELUDE``, ``editor_library_in``, the ``editor_library`` fixture).
This module adds what an editor's author does to it besides: edit its source while the studio
runs (``reload_editors``, which delivers the library file watcher's event, the process edge), and
press a key on its tab (``press_key``, as the page's key listener reports it). It reads back what
an editor drew into its tab (``text_in``) and what the error ledger recorded for it (``failures``).
"""

from __future__ import annotations

import shutil
import textwrap
from typing import Any

from nicegui import ui
from nicegui.testing import User

from haywire.core.di.context import get_error_ledger
from haywire.ui.editor.identity import SlotName
from tests.ui.slots.on_slot import EditorLibrary, panel_of
from tests.ui.widget.on_page import send

__all__ = ["failures", "press_key", "reload_editors", "text_in"]


def text_in(user: User, slot: SlotName, tab: str, name: str) -> str:
    """The text of the label marked ``data-mark=<name>`` that the editor of the tab ``tab`` drew."""
    (label,) = [
        el
        for el in panel_of(user, slot, tab).descendants()
        if isinstance(el, ui.label) and el.props.get("data-mark") == name
    ]
    return label.text


def reload_editors(library: EditorLibrary, stem: str, source: str) -> None:
    """Rewrite the library's module ``<stem>.py`` with ``source`` and report it, as the file watcher does.

    The watcher hands the registry a ``MODIFIED`` event for the file (``EditorRegistry.event_dispatcher``),
    which reloads the module and tells the wrappers of its editors. The module's compiled copy is
    removed first, so a rewrite within the same second is never read back from it.
    """
    from haywire.core.registry.events import FileChangeEvent, FileEventType

    path = library.folder / f"{stem}.py"
    path.write_text(textwrap.dedent(source))
    shutil.rmtree(library.folder / "__pycache__", ignore_errors=True)
    library.registry.event_dispatcher(
        FileChangeEvent(
            file_path=str(path),
            event_type=FileEventType.MODIFIED,
            library_identity=library.identity,
            timestamp=0.0,
        )
    )


def press_key(user: User, command_id: str, tab: str) -> None:
    """Press the keys of the command ``command_id`` on the tab ``tab``, as the key listener reports it.

    The listener (``KeymapListener``) matches the press against the session's keymap in the browser and
    sends ``hw-command`` with the command's id and the binding of the editor last clicked in.
    """
    from haywire.ui.components.keymap import KeymapListener

    assert user.client is not None
    (listener,) = [el for el in user.client.elements.values() if isinstance(el, KeymapListener)]
    send(user, listener, "hw-command", {"command_id": command_id, "binding_id": tab, "position": None})


def failures(since: int, editor: Any) -> list[Any]:
    """The error ledger's entries for ``editor`` recorded after the sequence number ``since``."""
    key = editor.class_identity.registry_key
    return list(get_error_ledger().query(since_seq=since, registry_key=key).entries)
