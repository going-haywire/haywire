"""The graph editor over doubles: what the files pass 3 has not yet rewritten still import.

A ``GraphEditor`` whose document, graph and Group definitions are stand-ins and whose drawing
half is stubbed. The tests that used these stood beside the editor's private state, which CS-V2
and CS-V3 rule out; their rewrites go through ``real_editor`` instead. This module goes with the
last file that imports it.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import MagicMock

import pytest

from haybale_graph_editor.editors.graph_editor import DOCUMENT_LEVEL, GraphEditor
from haybale_graph_editor.protocols import GraphContainer
from haybale_graph_editor.states.edit_state import EditState
from haywire.core.access import AccessTier, LevelMode, access_provider, set_access_provider
from haywire.core.session.context import SessionContext
from tests.access_stubs import TierStub


class _FakeDocument(GraphContainer):
    """A document container, standing in for a haystack entry."""

    def __init__(self, binding_id: str = "/tmp/graphs/main.haywire", graph_id: str = "doc_graph"):
        self._binding_id = binding_id
        self.editor = MagicMock()
        self.editor.graph = _FakeGraph(graph_id)
        self.path = Path(binding_id)
        self.unsaved = False

    @property
    def binding_id(self) -> str:
        return self._binding_id

    @property
    def display_name(self) -> str:
        return "main.haywire"

    def save(self, save_as: Path | None = None) -> str | None:
        return None


class _FakeGraph:
    """The parts of a graph the level machinery touches."""

    def __init__(self, graph_id: str):
        self.graph_id = graph_id
        self.filestem = graph_id
        self.node_wrappers: dict[str, Any] = {}
        self.subgraphs: dict[str, Any] = {}
        self.props = SimpleNamespace(open_locked=False)
        self.template_key: str | None = None

    def get_node_wrapper(self, node_id: str):
        return self.node_wrappers.get(node_id)

    def get_subgraph(self, key: str):
        return self.subgraphs.get(key)


def _definition(key: str = "sg_1", label: str = "Filter") -> Any:
    """A Subgraph that is bound to a card and sits in its host's table."""
    definition = _FakeGraph(f"graph_of_{key}")
    definition.key = key  # type: ignore[attr-defined]
    definition.label = label  # type: ignore[attr-defined]
    # One card object for the life of the stub: the editor watches its props
    # bag by identity, to tell a rebuilt card from the one it already follows.
    card = MagicMock()
    definition.graph_node_wrapper = lambda: card  # type: ignore[attr-defined]
    return definition


def _stub(method: Any) -> Any:
    """A method replaced by a MagicMock, typed as one again."""
    return cast(Any, method)


def _card(definition) -> Any:
    """A Graph-node wrapper resolving to ``definition`` (``None`` for a plain node)."""
    wrapper = MagicMock()
    wrapper.node.resolve_definition.return_value = definition
    return wrapper


def _placement_card(definition) -> Any:
    """A wrapper whose node is a macro placement, interior and all."""
    from haywire.barn.builtin.nodes.macro_node import MacroNode

    wrapper = MagicMock()
    wrapper.node = MagicMock(spec=MacroNode)
    type(wrapper.node).class_identity = MacroNode.class_identity
    wrapper.node.resolve_definition.return_value = definition
    return wrapper


def _editor(
    document: _FakeDocument | None = None, tier: AccessTier = AccessTier.ADMIN
) -> tuple[GraphEditor, Any, _FakeDocument]:
    """A GraphEditor holding ``document`` as its only level for a ``tier`` principal, ready to switch."""
    from haywire.ui.editor.wrapper import EditorWrapper

    document = document or _FakeDocument()
    wrapper = MagicMock()
    wrapper._binding_id = document.binding_id
    editor = GraphEditor(cast(EditorWrapper, wrapper))
    editor._project_state = cast(Any, SimpleNamespace(node_factory=MagicMock()))
    context = SimpleNamespace(
        principal=None,
        session_id="test",
        app_data=MagicMock(),
        session=MagicMock(),
        data=MagicMock(),
        can_edit=lambda: True,
        can_access=tier.satisfies,
        active_component=None,
        level_mode=LevelMode.VIEW,
    )
    editor._levels[DOCUMENT_LEVEL] = editor._new_level(cast(Any, context), DOCUMENT_LEVEL, document)

    # Nothing is mounted in a unit test, so the DOM-touching half is stubbed;
    # what is under test is which levels exist and which one is on screen.
    editor._mount_level = MagicMock()  # type: ignore[method-assign]
    editor._teardown_level = MagicMock()  # type: ignore[method-assign]
    editor._render_level_bar = MagicMock()  # type: ignore[method-assign]
    editor._update_header = MagicMock()  # type: ignore[method-assign]
    editor._claim_session_state = MagicMock()  # type: ignore[method-assign]
    return editor, context, document


def _descend(editor: GraphEditor, context, definition, node_id: str = "GraphNode_1") -> bool:
    """Put a card for ``definition`` in the level on screen, then step into it."""
    entry = editor._levels[editor._active_level].container
    graph = entry.editor.graph
    graph.node_wrappers[node_id] = _card(definition)
    if definition is not None:
        graph.subgraphs[definition.key] = definition
    return editor.descend_into(context, node_id)


def _claiming(editor: GraphEditor) -> GraphEditor:
    """Give ``editor`` back the real session-state claim the default fixture stubs."""
    editor._claim_session_state = GraphEditor._claim_session_state.__get__(editor)  # type: ignore[method-assign]
    return editor


def _select(editor: GraphEditor, context: Any, node: Any) -> Any:
    """Give the session ``node`` as its selection on ``editor``'s level on screen, as a canvas click does.

    The session's graph state is the one ``editor`` claimed for that level, and
    ``editor`` claims for real from here on. Returns the session's EditState.
    """
    from haybale_graph_editor.states.edit_state import EditState

    level = editor._levels[editor._active_level]
    edit_state = SimpleNamespace(
        active_node=node,
        active_edge=MagicMock(),
        selected_nodes={"n1"},
        selected_edges={"e1"},
        active_graph=level.container.editor.graph,
        active_graph_path=level.container.path,
        active_route=level.route,
        pending_reveal=None,
    )
    context.data = {EditState: edit_state}
    context.level_mode = level.route.mode()
    context.active_component = "lib:node:Blur"
    context.session = MagicMock()
    _claiming(editor)
    return edit_state


def _assert_selection_dropped(context: Any, edit_state: Any) -> None:
    from haywire.core.signals import SelectionMoved

    assert edit_state.active_node is None
    assert edit_state.active_edge is None
    assert edit_state.selected_nodes == set()
    assert edit_state.selected_edges == set()
    assert context.active_component is None
    published = [type(call.args[0]) for call in context.session.publish.call_args_list]
    assert SelectionMoved in published


def _two_tabs() -> tuple[GraphEditor, GraphEditor, Any, _FakeDocument]:
    """Two GraphEditor tabs on different documents in one session.

    Returns both editors, the session, and the second editor's document.
    """
    from haybale_graph_editor.states.graph_app_state import GraphAppState

    editor, context, document = _editor()
    other_document = _FakeDocument("/tmp/graphs/other.haywire", graph_id="other_graph")
    other, _context, _ = _editor(other_document)
    _claiming(other)
    documents = {document.binding_id: document, other_document.binding_id: other_document}
    context.app_data[GraphAppState].get.side_effect = documents.get
    return editor, other, context, other_document


@pytest.fixture(autouse=True)
def _restore_resolver() -> Iterator[None]:
    """Restore the access provider after a test; autouse in each module that imports it."""
    previous = access_provider()
    yield
    set_access_provider(previous)


def _session_context(tier: AccessTier) -> SessionContext:
    set_access_provider(TierStub(lambda name: tier))
    app = MagicMock()
    app.library_state_container = MagicMock()
    ctx = SessionContext(session_id="s1", app=app)
    ctx.principal = "someone"
    return ctx


def _locked_editor(
    tier: AccessTier, open_locked: bool = True, document: _FakeDocument | None = None
) -> tuple[GraphEditor, Any, _FakeDocument]:
    document = document or _FakeDocument()
    document.editor.graph.props = SimpleNamespace(open_locked=open_locked)  # type: ignore[assignment]
    editor, context, document = _editor(document)
    real = _session_context(tier)
    context.can_access = real.can_access
    context.can_edit = real.can_edit
    # The default fixture stubs the claim; the lock tests need the real one.
    editor._claim_session_state = GraphEditor._claim_session_state.__get__(editor)  # type: ignore[method-assign]
    context.data = {
        EditState: SimpleNamespace(
            active_graph=None,
            active_graph_path=None,
            active_route=None,
            active_node=None,
            active_edge=None,
            selected_nodes=set(),
            selected_edges=set(),
        )
    }
    context.level_mode = LevelMode.VIEW
    # Built through _new_level, so the level carries this session's route.
    editor._levels[DOCUMENT_LEVEL] = editor._new_level(context, DOCUMENT_LEVEL, document)
    return editor, context, document


_PLACEMENT_KEY = "macro_card_1"


def _placement_definition(key: str = "sg_p") -> Any:
    definition = _definition(key)
    definition.template_key = "lib:macro:Blur"
    return definition


def _open_placement(editor: GraphEditor, context: Any) -> None:
    """Enter a placement whose interior sits under ``_PLACEMENT_KEY``."""
    assert _descend(editor, context, _placement_definition(_PLACEMENT_KEY), node_id="card_1") is True
