"""HistoryEditor: the active file's undo history, newest first, with origin, interior path and marker."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import MagicMock

import pytest
from nicegui import ui
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from haybale_graph_editor.editors.history_editor import HistoryEditor, graph_path
from haybale_graph_editor.states.edit_state import EditState
from haybale_graph_editor.states.graph_app_state import GraphAppState
from haywire.core.graph.editor import Editor
from haywire.core.undo.base_action import ActionBase
from haywire.core.undo.config import UndoConfig
from haywire.core.undo.origin import StepOrigin

pytestmark = pytest.mark.unit

ALICE = StepOrigin("alice", "a1", "canvas")


def _graph(label: str = "", **subgraphs: Any) -> Any:
    graph = SimpleNamespace(label=label, subgraphs=subgraphs, graph_id=label or "root")
    for definition in subgraphs.values():
        definition.root_graph = graph
    graph.root_graph = graph
    return graph


class _Step(ActionBase):
    def __init__(self, name: str, graph: Any):
        super().__init__(name)
        self.graph = graph

    def _execute_impl(self) -> None:
        pass

    def _undo_impl(self) -> None:
        pass


class _Harness:
    """Draws a HistoryEditor over one open file and redraws it the way its wrapper does."""

    def __init__(self, active: Any, root: Any, *, grouping: bool = False) -> None:
        config = UndoConfig(
            enable_auto_grouping=grouping, enable_action_merging=False, grouping_time_window_ms=60_000
        )
        self.document = SimpleNamespace(
            binding_id="doc", display_name="Rig", editor=Editor(root, cast(Any, None), config)
        )
        state = GraphAppState()
        self.published: list[object] = []
        dispatcher = SimpleNamespace(broadcast=self.published.append)
        state._dispatcher = lambda: dispatcher  # type: ignore[assignment]
        state.register(cast(Any, self.document))
        self.ctx = SimpleNamespace(
            data={EditState: SimpleNamespace(active_graph=active)}, app_data={GraphAppState: state}
        )
        self.wrapper = MagicMock()
        self.wrapper.redraw.side_effect = self.redraw
        self.editor = HistoryEditor(self.wrapper)
        self.container: ui.element | None = None

    @property
    def history(self) -> Any:
        return self.document.editor.history_manager

    def mount(self) -> None:
        self.container = ui.column()
        self.redraw()

    def redraw(self) -> None:
        assert self.container is not None
        self.container.clear()
        self.editor.draw(self.ctx, self.container)  # type: ignore[arg-type]

    def labels(self) -> list[str]:
        assert self.container is not None
        return [el.text for el in self.container.descendants() if isinstance(el, ui.label)]

    def row(self, description: str) -> ui.element:
        """Return the clickable row whose first label reads ``description``."""
        assert self.container is not None
        for el in self.container.descendants():
            if isinstance(el, ui.label) and el.text == description:
                row: ui.element = el
                while "cursor-pointer" not in row._classes:
                    assert row.parent_slot is not None
                    row = row.parent_slot.parent
                return row
        raise AssertionError(f"no row {description!r}")


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def user() -> AsyncGenerator[User, None]:
    async with user_simulation() as u:
        yield u


async def _open(user: User, harness: _Harness) -> None:
    @ui.page("/")
    def page() -> None:
        harness.mount()

    await user.open("/")


def test_graph_path_walks_down_from_the_file() -> None:
    inner = _graph("Inner")
    group = _graph("Mixer", inner=inner)
    root = _graph(group=group)

    assert graph_path(root, root) == []
    assert graph_path(root, group) == ["Mixer"]
    assert graph_path(root, inner) == ["Mixer", "Inner"]
    assert graph_path(root, _graph("Gone")) is None
