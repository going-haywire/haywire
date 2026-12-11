"""The level bar's document tab follows the document's name, as the header and breadcrumb do (#457)."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Any, cast

import pytest
from nicegui import ui
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from haybale_graph_editor.protocols import GraphContainer
from haybale_graph_editor.states.graph_app_state import GraphAppState
from haywire.core.graph.base import BaseGraph
from haywire.core.graph.editor import Editor
from haywire.core.graph.scheduler import SyncScheduler
from haywire.core.graph.subgraph import SubgraphDefinition
from haywire.core.session.session import Session
from haywire.core.signals import GraphDataMutated
from haywire.ui.editor.wrapper import EditorWrapper
from tests.conftest import make_node
from tests.ui.user_wait import eventually

pytestmark = pytest.mark.integration

_GRAPH_EDITOR = "haybale-graph-editor:editor:GraphEditor"


class _GraphFile(GraphContainer):
    """A graph file as a source library hands it to the editor, named by its path.

    Keyed by its graph, so a save-as changes only its name and the tab keeps its binding.
    """

    def __init__(self, editor: Editor, path: Path) -> None:
        self.editor = editor
        self.path = path
        self.unsaved = False

    @property
    def binding_id(self) -> str:
        return self.editor.graph.graph_id

    @property
    def display_name(self) -> str:
        assert self.path is not None
        return self.path.stem

    def save(self, save_as: Path | None = None) -> str | None:
        if save_as is not None:
            self.path = save_as
        self.unsaved = False
        return None


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def user() -> AsyncGenerator[User, None]:
    async with user_simulation() as u:
        yield u


@pytest.fixture
def session(library_system, tmp_path: Path) -> Session:
    """A studio session over the booted libraries, with its workspace in ``tmp_path``."""
    from haywire.core.di.context import set_workspace_root
    from haywire.core.session.session_manager import SessionManager
    from haywire.core.session.workspace.manager import WorkspaceManager
    from haywire.core.signals import SignalDispatcher
    from tests.ui.harness.routes import _HarnessProjectState

    # The directory's autouse ``own_ambient_di`` restores the ambient root afterwards.
    set_workspace_root(tmp_path)
    app_state = _HarnessProjectState(library_system)
    manager = SessionManager(dispatcher=SignalDispatcher(), container=app_state.library_state_container)
    return manager.create_session(
        app_state=cast(Any, app_state), workspace_manager=WorkspaceManager(project_path=tmp_path)
    )


def _document_tab_text(panel: ui.element) -> list[str]:
    """Return the texts of the level bar's first tab."""
    tabs = [el for el in panel.descendants() if isinstance(el, ui.tab)]
    assert tabs, "the level bar shows no tabs"
    return [el.text for el in tabs[0].descendants() if isinstance(el, ui.label)]


@pytest.mark.anyio
async def test_a_save_as_inside_a_group_renames_the_document_tab(
    user: User, session: Session, library_system, tmp_path: Path
) -> None:
    graph = BaseGraph(filestem="Original", validation_scheduler=SyncScheduler())
    graph.add_subgraph(SubgraphDefinition(key="g1", label="Mixer", validation_scheduler=SyncScheduler()))
    card = make_node(graph, "haywire-core:node:GraphNode")
    cast(Any, card.node).bind_subgraph("g1")
    document = _GraphFile(Editor(graph, library_system.get_node_factory()), tmp_path / "Original.haywire")
    graphs = session.context.app_data[GraphAppState]
    graphs.register(document)
    registry = library_system.get_editor_registry()
    wrapper = EditorWrapper(
        _GRAPH_EDITOR, registry.get(_GRAPH_EDITOR), registry, session, binding_id=document.binding_id
    )
    panels: list[ui.element] = []

    @ui.page("/")
    def page() -> None:
        panels.append(ui.column())
        wrapper.draw(panels[0])

    try:
        await user.open("/")
        panel = panels[0]
        editor: Any = wrapper.instance
        assert editor.descend_into(session.context, card.node_id)
        assert "Original" in _document_tab_text(panel)

        document.save(save_as=tmp_path / "Renamed.haywire")
        session.publish(GraphDataMutated())

        await eventually(lambda: "Renamed" in _document_tab_text(panel))
        assert "Renamed" in _document_tab_text(panel)
    finally:
        wrapper.cleanup()
        graphs.unregister(document.binding_id)
