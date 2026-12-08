"""Tests for HaystackEditor dirty-removal confirmation flow."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from haybale_haystack.editors import haystack_editor as haystack_editor_module


@pytest.fixture
def editor_and_context():
    """Return (editor, context, app, haystack) with a real HaystackEditor."""
    from typing import cast

    from haybale_haystack.editors.haystack_editor import HaystackEditor
    from haywire.ui.editor.wrapper import EditorWrapper

    editor = HaystackEditor(cast(EditorWrapper, object()))
    haystack = MagicMock()
    haystack.save_graph = MagicMock(return_value=True)
    haystack.remove_entry = MagicMock(return_value=True)

    session = SimpleNamespace(
        session_id="sess-1",
        workspace_manager=None,
        signal=MagicMock(),
        publish=MagicMock(),
    )

    app = SimpleNamespace(
        haystack=haystack,
        workspace_root="/tmp/ws",
        session_manager=None,
    )

    # _remove_entry reads/writes is_active via
    # ctx.data[EditState].active_graph. Build a fake `data` whose
    # `[EditState]` lookup yields a stub with bare field values matching
    # the post-migration signal_field API (production code reads
    # ``edit.active_graph``, not ``edit.active_graph.value``), regardless
    # of the EditState class identity passed (important after library
    # hot-reload swaps in a new class object).
    edit_stub = SimpleNamespace(
        active_graph=None,
        active_graph_path=None,
        active_node=None,
        active_edge=None,
        active_port=None,
        selected_nodes=set(),
        selected_edges=set(),
        clipboard=None,
    )
    data = MagicMock()
    data.__getitem__.return_value = edit_stub
    data.edit_stub = edit_stub

    # Post-PR2: the editor calls ``ctx.app_data[HaystackState]`` instead
    # of ``app.haystack``. Make the AppDataNamespace stub return the same
    # haystack mock for any class key, so the existing assertions still
    # work without needing to import HaystackState here.
    app_data = MagicMock()
    app_data.__getitem__.return_value = haystack

    context = SimpleNamespace(
        app=app,
        session=session,
        active_graph=None,
        active_graph_path=None,
        data=data,
        app_data=app_data,
        # An edit principal: removing an entry needs edit.
        can_access=lambda _required: True,
    )
    return editor, context, app, haystack


def _make_entry(
    path=None,
    unsaved: bool = False,
    is_executing: bool = False,
    binding_id: str = "/tmp/a.haywire",
):
    graph = object()
    return SimpleNamespace(
        graph=graph,
        path=path,
        unsaved=unsaved,
        is_executing=is_executing,
        binding_id=binding_id,
        display_name="a.haywire",
        stop_execution=MagicMock(),
    )


def test_remove_stale_binding_id_does_not_crash_or_remove(editor_and_context):
    """A row click after the haystack was hot-reloaded resolves to None.

    Re-resolution via _resolve_entry returns None and notifies — the
    handler bails before confirm_modal is called. No crash, no orphan.
    """
    editor, context, app, haystack = editor_and_context
    haystack.get_by_id = MagicMock(return_value=None)

    with (
        patch.object(haystack_editor_module, "confirm_modal") as mock_modal,
        patch.object(haystack_editor_module.ui, "notify") as mock_notify,
    ):
        editor._on_entry_delete("__unsaved_42__", context)

    mock_modal.assert_not_called()
    haystack.remove_entry.assert_not_called()
    mock_notify.assert_called()


def test_remove_executing_entry_blocked_before_dialog(editor_and_context):
    editor, context, app, haystack = editor_and_context
    entry = _make_entry(path="/tmp/a.haywire", unsaved=True, is_executing=True)
    haystack.get_by_id = MagicMock(return_value=entry)

    with (
        patch.object(haystack_editor_module, "confirm_modal") as mock_modal,
        patch.object(haystack_editor_module.ui, "notify") as mock_notify,
    ):
        editor._on_entry_delete(entry.binding_id, context)

    mock_modal.assert_not_called()
    haystack.remove_entry.assert_not_called()
    # The guard message should have been shown
    mock_notify.assert_called()
