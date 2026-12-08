"""Graph notices on the haystack row: icon with count, popup lines, action gating, per-editor dismiss."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import MagicMock

import pytest
from nicegui import Client, ui

from haybale_graph_editor.notices import GraphNotice
from haybale_graph_editor.states.edit_state import EditState
from haybale_graph_editor.states.graph_app_state import GraphAppState
from haybale_haystack.editors import haystack_editor as haystack_editor_module
from haybale_haystack.editors.haystack_editor import HaystackEditor
from haybale_haystack.graph_entry import EntryKind
from haybale_haystack.states.haystack_state import HaystackState
from haywire.core.access import AccessTier, access_provider, set_access_provider
from haywire.core.session.context import SessionContext
from haywire.core.undo.no_op_history_manager import NoOpHistoryManager
from haywire.ui.editor.wrapper import EditorWrapper
from tests.access_stubs import TierStub

pytestmark = pytest.mark.unit


@dataclass
class _Editor:
    graph: object = None
    history_manager: Any = field(default_factory=NoOpHistoryManager)


@dataclass
class _Container:
    binding_id: str
    editor: Any = field(default_factory=_Editor)


@pytest.fixture(autouse=True)
def _restore_resolver():
    previous = access_provider()
    yield
    set_access_provider(previous)


def _noop_page() -> None:
    pass


@pytest.fixture
def setup(monkeypatch):
    from nicegui import core

    monkeypatch.setattr(core, "loop", None)  # no signal emission needed
    set_access_provider(TierStub(lambda name: AccessTier.ADMIN))
    gas = GraphAppState()
    gas.register(cast(Any, _Container("id")))
    entry = SimpleNamespace(
        binding_id="id",
        path=Path("/tmp/a.haywire"),
        unsaved=False,
        graph=object(),
        is_executing=False,
        kind=EntryKind.GRAPH,
        display_name="a",
    )
    hs = MagicMock()
    hs.entries_of_kind = MagicMock(side_effect=lambda kind: [entry] if kind.is_executable() else [])
    context = SessionContext(session_id="s1", app=MagicMock())
    context.principal = "someone"
    app_data = MagicMock()
    app_data.__getitem__.side_effect = lambda key: {HaystackState: hs, GraphAppState: gas}[key]
    context.app_data = app_data
    context.data[EditState].active_graph = None
    editor = HaystackEditor(cast(EditorWrapper, object()))
    return editor, context, gas


def _render(editor: HaystackEditor, context: SessionContext) -> list[Any]:
    client = Client(cast(Any, _noop_page), request=None)
    with client:
        with ui.column():
            editor._list_container = ui.column()
            editor._render_list(context)
    return list(client.elements.values())


def _marked(elements: list[Any], mark: str) -> list[Any]:
    return [el for el in elements if el.props.get("data-hw-mark") == mark]


def _notice_icon(button: Any) -> Any:
    """Return the q-icon inside the notice button."""
    (icon,) = button.default_slot.children
    return icon


def test_action_hidden_below_requires(setup):
    editor, context, gas = setup
    gas.post_notice("id", GraphNotice("t:a", "x", "Show", lambda c: None, AccessTier.ADMIN))
    set_access_provider(TierStub(lambda name: AccessTier.VIEW))
    elements = _render(editor, context)
    assert _marked(elements, "graph-notice-action") == []
    assert any(isinstance(el, ui.label) and el.text == "x" for el in elements)


def test_action_runs_with_session_context(setup, monkeypatch):
    editor, context, gas = setup
    action = MagicMock()
    gas.post_notice("id", GraphNotice("t:a", "x", "Show", action, AccessTier.ADMIN))
    elements = _render(editor, context)
    (btn,) = _marked(elements, "graph-notice-action")
    assert btn.text == "Show"
    popup = editor._notice_popups[0]
    monkeypatch.setattr(type(popup), "close", lambda self: None)
    monkeypatch.setattr(haystack_editor_module.ui, "context", SimpleNamespace(client=MagicMock()))
    editor._run_notice_action(gas.notices("id")[0], popup, context)
    action.assert_called_once_with(context)


def _render_keep(editor: HaystackEditor, context: SessionContext) -> Client:
    client = Client(cast(Any, _noop_page), request=None)
    with client:
        with ui.column():
            editor._list_container = ui.column()
            editor._render_list(context)
    return client


def _dismiss_buttons(client: Client) -> list[Any]:
    return [el for el in client.elements.values() if el.props.get("icon") == "close"]


def test_dismiss_button_hides_for_this_editor_only(setup):
    editor, context, gas = setup
    gas.post_notice("id", GraphNotice("t:a", "x", dismissable=True))
    other = HaystackEditor(cast(EditorWrapper, object()))
    client = _render_keep(editor, context)
    assert len(_marked(list(client.elements.values()), "graph-notice")) == 1
    (btn,) = _dismiss_buttons(client)
    event = {"listener_id": next(iter(btn._event_listeners)), "args": []}
    for listener in list(btn._event_listeners.values()):
        if listener.type == "click":
            event["listener_id"] = listener.id
    btn._handle_event(event)
    assert ("id", "t:a") in editor._dismissed_notices
    assert _marked(list(client.elements.values()), "graph-notice") == []
    assert len(_marked(_render(other, context), "graph-notice")) == 1
    assert [n.key for n in gas.notices("id")] == ["t:a"]


def test_dismiss_button_only_when_dismissable(setup):
    editor, context, gas = setup
    gas.post_notice("id", GraphNotice("t:a", "sticky"))
    assert _dismiss_buttons(_render_keep(editor, context)) == []
    gas.post_notice("id", GraphNotice("t:b", "loose", dismissable=True))
    assert len(_dismiss_buttons(_render_keep(editor, context))) == 1


def test_row_uses_generic_icon_when_icons_differ(setup):
    editor, context, gas = setup
    gas.post_notice("id", GraphNotice("t:a", "a", icon="model_training"))
    gas.post_notice("id", GraphNotice("t:b", "b"))
    (button,) = _marked(_render(editor, context), "graph-notice")
    assert _notice_icon(button).props["name"] == "error_outline"
