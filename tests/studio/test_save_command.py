"""Save (Mod+S) saves the focused editor's document: the haystack, a file, a component's source.

The keymap the studio's shell sends the browser binds Mod+S to Save in each editor that has a
document to save; the browser's key listener reports the press for the editor it targets, and
that editor saves. The graph editor's Save is tested on a real editor in
``tests/graph_editor/test_graph_editor_commands_real.py``.

The shell is the studio's real one (``real_shell.py``). A key press is delivered as the
browser's key listener reports it (``KeymapListener``'s ``hw-command``, which NiceGUI names
``hwCommand``). The component whose source is edited is a model catalog, a JSON file under
``tmp_path`` registered for ``haybale-TEST_A``, a library the test library system holds as an
editable install (the read-only case registers it for the framework's own library instead): a
save writes no library's own file.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from nicegui import ui
from nicegui.testing.user_interaction import UserInteraction

from haybale_graph_editor.editors.graph_editor import GraphEditor
from haybale_haystack import persistence
from haybale_haystack.editors.haystack_editor import HaystackEditor
from haybale_studio.editors.code_editor import CodeEditor
from haybale_studio.editors.component_source_editor import ComponentSourceEditor
from haybale_studio.editors.error_navigation import open_component_source, open_file_in_studio
from haywire.api.workbench import hui
from haywire.core.signals import Reveal
from haywire.ui.components.keymap.keymap_listener import KeymapListener
from haywire.ui.editor.identity import SlotName
from tests.core.test_catalog.test_catalog_registry import OMDB_DEMO
from tests.haystack.real_haystack import saved
from tests.studio.real_shell import binding, shown_in, shown_panel
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


def _listener(user: Any) -> Any:
    (listener,) = [el for el in user.client.elements.values() if isinstance(el, KeymapListener)]
    return listener


def _press_save(user: Any, editor_binding: str) -> None:
    """Press Mod+S with ``editor_binding``'s editor targeted, as the browser's key listener reports it."""
    payload = {"command_id": "save", "binding_id": editor_binding, "position": None, "text": ""}
    UserInteraction(user, {_listener(user)}, None).trigger("hwCommand", payload)


def _source(panel: Any) -> Any:
    (editor,) = [el for el in panel.descendants() if isinstance(el, ui.codemirror)]
    return editor


_EDITABLE = "haybale-TEST_A"  # an editable install in the test library system
_FRAMEWORK = "haywire-core"  # the framework's own library, a folder install, not editable


def _catalog_text(name: str) -> str:
    return json.dumps({**OMDB_DEMO, "name": name}, indent=2)


@dataclass
class Catalog:
    """A registered catalog file: its path, its registry key, and what delivers the watcher's events."""

    path: Path
    key: str
    identity: Any
    registry: Any

    def changed_on_disk(self, text: str) -> None:
        """Write ``text`` to the file, and deliver the file watcher's event for it."""
        from haywire.core.registry.events import FileChangeEvent, FileEventType

        self.path.write_text(text, encoding="utf-8")
        self.registry.event_dispatcher(
            FileChangeEvent(
                file_path=str(self.path),
                event_type=FileEventType.MODIFIED,
                library_identity=self.identity,
                timestamp=0.0,
            )
        )


@contextmanager
def _registered(folder: Path, library: str, library_system: Any) -> Iterator[Catalog]:
    """``Demo``, a catalog written into ``folder`` and registered for ``library``; removed after."""
    from haywire.core.library.identity import LibraryIdentity

    folder.mkdir()
    path = folder / "Demo.json"
    path.write_text(_catalog_text("Demo"), encoding="utf-8")
    identity = LibraryIdentity(label=library, name=library, folder_path=str(folder), module_name=library)
    registry = library_system.get_catalog_registry()
    registry.add_folder(str(folder), identity)
    try:
        yield Catalog(path=path, key=f"{library}:catalog:Demo", identity=identity, registry=registry)
    finally:
        registry.remove_folder(str(folder), identity)


@pytest.fixture
def catalog(tmp_path, library_system) -> Iterator[Catalog]:
    """``Demo``, in a library whose components may be edited in place."""
    with _registered(tmp_path / "catalogs", _EDITABLE, library_system) as registered:
        yield registered


async def test_the_keymap_binds_mod_s_to_save_in_each_editor_with_a_document(studio_user, open_shell):
    await open_shell()

    editors = _listener(studio_user).props["keymap"]["editors"]

    for editor in (GraphEditor, HaystackEditor, CodeEditor, ComponentSourceEditor):
        assert editors[editor.class_identity.registry_key]["Mod+S"] == "save", editor.__name__


async def test_save_saves_the_loaded_haystack(studio_user, studio, haystack, tmp_path, open_shell):
    saved(haystack, tmp_path / "graphs" / "a.haywire")
    haystack.save_haystack("hs1")
    before = persistence.haystack_path(tmp_path, "hs1").read_text(encoding="utf-8")
    saved(haystack, tmp_path / "graphs" / "b.haywire")
    await open_shell()
    with studio_user:
        studio.session.publish(Reveal(editor=HaystackEditor))
    assert await eventually(lambda: shown_in(studio_user, SlotName.ACTION) == binding(HaystackEditor))

    _press_save(studio_user, binding(HaystackEditor))

    assert not haystack.is_haystack_dirty
    assert persistence.haystack_path(tmp_path, "hs1").read_text(encoding="utf-8") != before


async def test_save_writes_the_code_editors_file(studio_user, studio, tmp_path, open_shell):
    path = tmp_path / "thing.py"
    path.write_text("x = 1\n", encoding="utf-8")
    await open_shell()
    with studio_user:
        open_file_in_studio(str(path), None, studio.session.context)
    tab = binding(CodeEditor, str(path))
    assert await eventually(lambda: shown_in(studio_user, SlotName.EDIT) == tab)
    _source(shown_panel(studio_user, SlotName.EDIT)).value = "x = 2\n"  # the user's typing

    _press_save(studio_user, tab)

    assert path.read_text(encoding="utf-8") == "x = 2\n"


async def _component_source(user: Any, studio: Any, open_shell: Any, key: str) -> Any:
    """Open the studio with ``key``'s source shown; return the panel it is drawn in."""
    await open_shell()
    with user:
        open_component_source(key, studio.session.context)
    assert await eventually(lambda: shown_in(user, SlotName.CONTEXT) == binding(ComponentSourceEditor))
    panel = shown_panel(user, SlotName.CONTEXT)
    assert await eventually(lambda: [el for el in panel.descendants() if isinstance(el, ui.codemirror)])
    return panel


def _save_buttons(panel: Any) -> list[Any]:
    return [
        el
        for el in panel.descendants()
        if isinstance(el, ui.button) and el.props.get("icon") == hui.icon.save
    ]


def _conflict_banner(panel: Any) -> Any:
    """The banner shown over a buffer whose file changed on disk: the row with the warning icon."""
    (icon,) = [
        el
        for el in panel.descendants()
        if isinstance(el, ui.icon) and el.props.get("name") == hui.icon.warning
    ]
    assert icon.parent_slot is not None
    return icon.parent_slot.parent


async def test_save_writes_a_components_source_and_hides_save(studio_user, studio, open_shell, catalog):
    panel = await _component_source(studio_user, studio, open_shell, catalog.key)
    _source(panel).value = _catalog_text("ours")
    (save,) = _save_buttons(panel)
    assert save.visible

    _press_save(studio_user, binding(ComponentSourceEditor))

    assert catalog.path.read_text(encoding="utf-8") == _catalog_text("ours")
    assert not save.visible


@pytest.fixture
async def changed_on_disk(studio_user, studio, open_shell, catalog) -> tuple[Any, Catalog]:
    """``(panel, catalog)``: the catalog's source edited in the viewer, then its file changed on disk.

    The change arrives as the file watcher delivers it.
    """
    panel = await _component_source(studio_user, studio, open_shell, catalog.key)
    _source(panel).value = _catalog_text("ours")
    catalog.changed_on_disk(_catalog_text("theirs"))
    assert await eventually(lambda: _conflict_banner(panel).visible)
    return panel, catalog


async def test_save_does_not_overwrite_a_change_on_disk(studio_user, changed_on_disk):
    """While the banner shows, only its Save anyway overwrites what someone else wrote."""
    panel, catalog = changed_on_disk

    _press_save(studio_user, binding(ComponentSourceEditor))

    assert catalog.path.read_text(encoding="utf-8") == _catalog_text("theirs")
    assert _conflict_banner(panel).visible


async def test_save_anyway_overwrites_a_change_on_disk(studio_user, changed_on_disk):
    panel, catalog = changed_on_disk

    *_reload, save_anyway = [el for el in _conflict_banner(panel).descendants() if isinstance(el, ui.button)]
    UserInteraction(studio_user, {save_anyway}, None).click()

    assert catalog.path.read_text(encoding="utf-8") == _catalog_text("ours")
    assert not _conflict_banner(panel).visible


async def test_a_read_only_components_source_is_not_saved(
    studio_user, studio, open_shell, library_system, tmp_path
):
    """A source not installed for editing shows no Save; the key must not write it either."""
    with _registered(tmp_path / "framework", _FRAMEWORK, library_system) as catalog:
        os.utime(catalog.path, ns=(0, 0))  # a write of the same text would still move it
        panel = await _component_source(studio_user, studio, open_shell, catalog.key)
        assert _save_buttons(panel) == []

        _press_save(studio_user, binding(ComponentSourceEditor))

        assert catalog.path.stat().st_mtime_ns == 0
