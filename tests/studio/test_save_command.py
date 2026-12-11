"""The four saving editors take Save (Mod+S): the haystack, code and component source editors.

The graph editor's Save is tested on a real editor in
``tests/graph_editor/test_graph_editor_commands_real.py``.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest

from haybale_graph_editor.editors.graph_editor import GraphEditor

pytestmark = pytest.mark.unit


def test_the_four_saving_editors_bind_mod_s():
    from haybale_haystack.editors.haystack_editor import HaystackEditor
    from haybale_studio.editors.code_editor import CodeEditor
    from haybale_studio.editors.component_source_editor import ComponentSourceEditor
    from haywire.core.signals import Save
    from haywire.ui.keymap import build_keymap

    keymap = build_keymap(
        {"g": GraphEditor, "h": HaystackEditor, "c": CodeEditor, "s": ComponentSourceEditor},
        lambda _tier: True,
    )

    for key in ("g", "h", "c", "s"):
        assert keymap.editors[key]["Mod+S"].command is Save


def test_haystack_and_code_editors_save_on_the_command():
    from haybale_haystack.editors.haystack_editor import HaystackEditor
    from haybale_studio.editors.code_editor import CodeEditor
    from haywire.core.signals import Save

    haystack: Any = object.__new__(HaystackEditor)
    haystack._on_save_haystack_in_place = MagicMock()
    context = SimpleNamespace()
    haystack._on_save(context, Save(binding_id="haystack"))
    haystack._on_save_haystack_in_place.assert_called_once_with(context)

    code: Any = object.__new__(CodeEditor)
    code._save = MagicMock()
    code._on_save(context, Save(binding_id="/tmp/a.py"))
    code._save.assert_called_once_with()


def _component_source(path, monkeypatch, *, editable: bool) -> Any:
    from nicegui import ui

    from haybale_studio.editors.component_source_editor import ComponentSourceEditor

    monkeypatch.setattr(ui, "notify", MagicMock())

    path.write_text("old", encoding="utf-8")
    source: Any = object.__new__(ComponentSourceEditor)
    source._path = path
    source._is_editable = editable
    source._content = "new"
    source._original = "old"
    source._pinned = True
    source._conflict = False
    source._refresh_chrome = MagicMock()
    return source


def test_component_source_saves_on_the_command(tmp_path, monkeypatch):
    from haywire.core.signals import Save

    source = _component_source(tmp_path / "toggle.py", monkeypatch, editable=True)

    source._on_save(SimpleNamespace(), Save(binding_id="source"))

    assert (tmp_path / "toggle.py").read_text(encoding="utf-8") == "new"
    assert source._pinned is False


def test_the_command_does_not_overwrite_a_change_on_disk(tmp_path, monkeypatch):
    """While the file-changed banner shows, only its Save anyway overwrites."""
    from haywire.core.signals import Save

    source = _component_source(tmp_path / "toggle.py", monkeypatch, editable=True)
    source._conflict = True

    source._on_save(SimpleNamespace(), Save(binding_id="source"))

    assert (tmp_path / "toggle.py").read_text(encoding="utf-8") == "old"
    assert source._pinned is True
    assert source._conflict is True


def test_save_anyway_overwrites_a_change_on_disk(tmp_path, monkeypatch):
    source = _component_source(tmp_path / "toggle.py", monkeypatch, editable=True)
    source._conflict = True

    source._save(overwrite_disk_change=True)

    assert (tmp_path / "toggle.py").read_text(encoding="utf-8") == "new"
    assert source._conflict is False


def test_a_read_only_component_source_is_not_saved(tmp_path, monkeypatch):
    """An installed library's source has no Save button; the key must not write it either."""
    from haywire.core.signals import Save

    source = _component_source(tmp_path / "toggle.py", monkeypatch, editable=False)

    source._on_save(SimpleNamespace(), Save(binding_id="source"))

    assert (tmp_path / "toggle.py").read_text(encoding="utf-8") == "old"


def test_component_source_hides_save_after_saving(tmp_path, monkeypatch):
    """Moved from ``tests/graph_editor/test_save_shown_only_when_dirty.py``.

    On a real editor the save would write a library's own source file, so the case stays on a
    built editor with this file's others until they move to a real one together.
    """
    source = _component_source(tmp_path / "toggle.py", monkeypatch, editable=True)
    del source._refresh_chrome  # the editor's own: it shows Save while the text differs
    source._pin_banner = source._conflict_banner = None
    source._save_button = MagicMock()

    source._save()

    source._save_button.set_visibility.assert_called_with(False)
