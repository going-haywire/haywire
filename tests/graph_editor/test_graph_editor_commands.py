"""GraphEditor answers the keyboard EditorCommands on the canvas of the level on screen."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import MagicMock

import pytest

from haybale_graph_editor.access import level_mode
from haybale_graph_editor.editors import graph_editor as graph_editor_module
from haybale_graph_editor.editors.graph_editor import DOCUMENT_LEVEL, GraphEditor, _Level
from haywire.core.access import LevelMode
from haywire.core.graph.edit_route import EditRoute
from haywire.core.signals import (
    Copy,
    Cut,
    Delete,
    Duplicate,
    Paste,
    Redo,
    SelectAll,
    ToggleLock,
    ToggleStageView,
    Undo,
)
from tests.access_stubs import TierStub

pytestmark = pytest.mark.unit

BINDING = "/tmp/graphs/main.haywire"


def _editor(canvas_manager: Any = None) -> tuple[GraphEditor, Any, Any]:
    """A GraphEditor with one document level holding ``canvas_manager``."""
    from haywire.ui.editor.wrapper import EditorWrapper

    document = SimpleNamespace(editor=MagicMock(), path=Path(BINDING), unsaved=False)
    wrapper = MagicMock()
    wrapper._binding_id = BINDING
    editor = GraphEditor(cast(EditorWrapper, wrapper))
    level = _Level(
        key=DOCUMENT_LEVEL,
        container=cast(Any, document),
        canvases={"patch": canvas_manager} if canvas_manager is not None else {},
    )
    level.route = EditRoute(lambda: document.editor, lambda: LevelMode.EDIT)
    editor._levels[DOCUMENT_LEVEL] = level
    context = SimpleNamespace(session=MagicMock(), data=MagicMock(), principal="alice", session_id="s1234")
    return editor, context, document


def _real_context(tier: Any) -> Any:
    from haywire.core.access import set_access_provider
    from haywire.core.session.context import SessionContext

    set_access_provider(TierStub(lambda name: tier))
    ctx = SessionContext(session_id="s1", app=MagicMock())
    ctx.principal = "someone"
    return ctx


@pytest.fixture(autouse=True)
def _restore_resolver():
    from haywire.core.access import access_provider, set_access_provider

    previous = access_provider()
    yield
    set_access_provider(previous)


def _route_for(editor: GraphEditor, ctx: Any) -> None:
    """Give the document level the route the editor builds: its mode follows ``ctx`` and the lock."""
    level = editor._levels[DOCUMENT_LEVEL]
    level.route = EditRoute(lambda: level.container.editor, lambda: level_mode(ctx.can_access, level.locked))


def test_locked_level_refuses_every_command_but_the_toggles():
    from haywire.core.access import AccessTier

    editor, _, _ = _editor(MagicMock())
    editor._levels[DOCUMENT_LEVEL].locked = True
    ctx = _real_context(AccessTier.ADMIN)
    _route_for(editor, ctx)
    for command in (Undo, Redo, Delete, Paste, Cut, Duplicate):
        assert editor.accepts_command(ctx, command(binding_id=BINDING)) is False
    for allowed in (ToggleLock, ToggleStageView):
        assert editor.accepts_command(ctx, allowed(binding_id=BINDING)) is True


def test_select_all_passes_below_edit_and_copy_does_not():
    """Selecting is looking; copying acts on the selection."""
    from haywire.core.access import AccessTier

    editor, _, _ = _editor(MagicMock())
    editor._levels[DOCUMENT_LEVEL].locked = True
    ctx = _real_context(AccessTier.ADMIN)
    _route_for(editor, ctx)
    assert editor.accepts_command(ctx, Copy(binding_id=BINDING)) is False
    assert editor.accepts_command(ctx, SelectAll(binding_id=BINDING)) is True


def test_an_unlocked_edit_level_accepts_every_command():
    from haywire.core.access import AccessTier

    editor, _, _ = _editor(MagicMock())
    ctx = _real_context(AccessTier.EDIT)
    _route_for(editor, ctx)
    for command in (Copy, SelectAll, Undo, Delete, Paste, ToggleLock, ToggleStageView):
        assert editor.accepts_command(ctx, command(binding_id=BINDING)) is True


def test_save_ignores_the_lock(monkeypatch):
    from haywire.core.access import AccessTier

    monkeypatch.setattr(graph_editor_module.ui, "notify", MagicMock())
    editor, _, document = _editor(MagicMock())
    editor._levels[DOCUMENT_LEVEL].locked = True
    editor._update_header = MagicMock()  # type: ignore[method-assign]
    document.save = MagicMock(return_value=None)
    ctx = _real_context(AccessTier.EDIT)
    ctx.session = MagicMock()
    editor._save_graph(ctx)
    document.save.assert_called_once_with()


def test_save_refused_below_edit(monkeypatch):
    from haywire.core.access import AccessTier

    notify = MagicMock()
    monkeypatch.setattr(graph_editor_module.ui, "notify", notify)
    editor, _, document = _editor(MagicMock())
    document.save = MagicMock()
    ctx = _real_context(AccessTier.OPERATE)
    editor._save_graph(ctx)
    document.save.assert_not_called()
    notify.assert_called_once()


def _save_macro(monkeypatch, tier: Any) -> tuple[Any, MagicMock]:
    """Save a macro document (``.hwm``) as a ``tier`` principal; returns ``(document, notify)``."""
    notify = MagicMock()
    monkeypatch.setattr(graph_editor_module.ui, "notify", notify)
    editor, _, document = _editor(MagicMock())
    document.path = Path("/lib/macros/gain.hwm")
    editor._update_header = MagicMock()  # type: ignore[method-assign]
    document.save = MagicMock(return_value=None)
    ctx = _real_context(tier)
    ctx.session = MagicMock()
    editor._save_graph(ctx)
    return document, notify


def test_saving_a_macro_is_refused_below_admin(monkeypatch):
    from haywire.core.access import AccessTier

    document, notify = _save_macro(monkeypatch, AccessTier.EDIT)
    document.save.assert_not_called()
    assert "admin" in notify.call_args.args[0]


def test_an_admin_saves_a_macro(monkeypatch):
    from haywire.core.access import AccessTier

    document, _ = _save_macro(monkeypatch, AccessTier.ADMIN)
    document.save.assert_called_once_with()


def _noop_page() -> None:  # registration target for a headless Client
    pass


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
