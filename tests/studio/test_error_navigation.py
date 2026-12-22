"""Navigation from an error, a component or a file to the studio surface that shows it.

The helpers of ``haybale_studio.editors.error_navigation`` publish a reveal that names no editor
and stop; the editor class that answers claims it (``@reveal_on``) and the studio's shell brings
it into view. A file the code editor can't edit opens nothing. Each test calls a helper with the
context of a real session whose shell is drawn on a page (``real_shell.py``) and reads what the
shell shows. The Errors editor's own menu, which calls them, is tested in
``test_errors_editor_navigation.py``.
"""

from __future__ import annotations

from typing import Any

import pytest

from haybale_graph_editor.editors.graph_editor import GraphEditor
from haybale_graph_editor.states.edit_state import EditState
from haybale_studio.editors.code_editor import CodeEditor
from haybale_studio.editors.component_docs_editor import ComponentDocsEditor
from haybale_studio.editors.component_source_editor import ComponentSourceEditor
from haybale_studio.editors.error_navigation import (
    open_component,
    open_component_docs,
    open_component_source,
    open_file_in_studio,
    reveal_instance,
)
from haywire.core.errors.haywire_exception import HaywireException
from haywire.ui.editor.identity import SlotName
from tests.haystack.real_haystack import ADD, saved
from tests.studio.real_shell import binding, shown_in, tabs_in
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


@pytest.fixture
async def context(studio_user, studio, open_shell) -> Any:
    """The session's context, with its shell drawn: what a helper is called with."""
    await open_shell()
    return studio.session.context


async def test_a_components_source_is_shown_in_the_context_slot(studio_user, context):
    with studio_user:
        open_component_source(ADD, context)

    assert await eventually(
        lambda: shown_in(studio_user, SlotName.CONTEXT) == binding(ComponentSourceEditor)
    )
    assert context.active_component == ADD


async def test_a_components_docs_are_shown_in_the_context_slot(studio_user, context):
    """Docs and source are two signals: one claimed by the docs viewer, the other by the source viewer."""
    with studio_user:
        open_component_docs(ADD, context)

    assert await eventually(lambda: shown_in(studio_user, SlotName.CONTEXT) == binding(ComponentDocsEditor))
    assert context.active_component == ADD


async def test_an_errors_component_is_shown_by_its_registry_key(studio_user, context):
    with studio_user:
        assert open_component(HaywireException.create("x", registry_key=ADD), context) is True

    assert await eventually(
        lambda: shown_in(studio_user, SlotName.CONTEXT) == binding(ComponentSourceEditor)
    )
    assert context.active_component == ADD


async def test_an_error_naming_no_component_shows_none(studio_user, context):
    before = shown_in(studio_user, SlotName.CONTEXT)

    with studio_user:
        assert open_component(HaywireException.create("x"), context) is False

    assert shown_in(studio_user, SlotName.CONTEXT) == before
    assert context.active_component is None


async def test_a_file_the_code_editor_edits_opens_in_a_tab_of_its_own(studio_user, context, tmp_path):
    path = tmp_path / "thing.py"
    path.write_text("x = 1\n", encoding="utf-8")

    with studio_user:
        open_file_in_studio(str(path), 1, context)

    assert await eventually(lambda: shown_in(studio_user, SlotName.EDIT) == binding(CodeEditor, str(path)))
    assert context.active_file == path


async def test_a_file_the_code_editor_cannot_edit_opens_nothing(studio_user, context, tmp_path):
    """The code editor's claim decides, not the helper: a binary file is not opened as text."""
    path = tmp_path / "thing.bin"
    path.write_bytes(b"\x00\x01")

    with studio_user:
        open_file_in_studio(str(path), None, context)

    assert tabs_in(studio_user, SlotName.EDIT) == []
    assert context.active_file is None


@pytest.fixture
def linked(haystack, tmp_path) -> Any:
    """A saved graph of two nodes, the first's ``done`` linked to the second's ``exec``; no tab open."""
    entry = saved(haystack, tmp_path / "graphs" / "a.haywire", ["haybale-testing:node:PrintProbeNode"] * 2)
    first, second = entry.graph.node_wrappers
    assert entry.editor.create_edge(first, "done", second, "exec")
    return entry


def _active(context: Any) -> tuple[str | None, str | None]:
    edit = context.data[EditState]
    node = edit.active_node.node_id if edit.active_node is not None else None
    edge = edit.active_edge.edge_id if edit.active_edge is not None else None
    return node, edge


@pytest.mark.parametrize("named", ["node", "edge"])
async def test_an_errors_instance_is_revealed_in_its_graph(studio_user, context, linked, named):
    _first, second = linked.graph.node_wrappers
    (edge,) = linked.graph.edge_wrappers
    error = HaywireException.create("x")
    error.enrich(
        graph_id=linked.graph.graph_id, **({"node_id": second} if named == "node" else {"edge_id": edge})
    )

    with studio_user:
        reveal_instance(error, context)

    assert await eventually(
        lambda: shown_in(studio_user, SlotName.EDIT) == binding(GraphEditor, linked.binding_id)
    )
    expected = (second, None) if named == "node" else (None, edge)
    assert await eventually(lambda: _active(context) == expected)


async def test_an_error_naming_no_graph_reveals_nothing(studio_user, context, linked):
    error = HaywireException.create("x")
    error.enrich(node_id=next(iter(linked.graph.node_wrappers)))

    with studio_user:
        reveal_instance(error, context)

    assert tabs_in(studio_user, SlotName.EDIT) == []
