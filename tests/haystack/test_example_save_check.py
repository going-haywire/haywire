"""Every save of a graph in a project library's example folder checks it, not only Save as Example (#505)."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from haywire.core.graph.base import BaseGraph
from haywire.core.volumes import EXAMPLES_KEY, PROJECT_KEY, VolumePath

pytestmark = pytest.mark.integration

LIST_FILES = "haybale-core:node:ListFilesNode"


@pytest.fixture
def haystack(library_system, project_root: Path) -> Iterator[Any]:
    """The library system's own HaystackState, enabled with this repository as the open project.

    haybale-example lies below the project's barn/, so it is one of the project's libraries.
    """
    from haybale_haystack.states.haystack_state import HaystackState
    from haywire.core.di import context as di_context
    from haywire.core.state import LibraryStateContainer

    state = library_system.injector.get(LibraryStateContainer).get(HaystackState)
    di_context.set_workspace_root(project_root)
    state.on_enable()
    before = {entry.binding_id for entry in state.all_entries()}
    yield state
    for entry in state.all_entries():
        if entry.binding_id not in before:
            state.remove_entry(entry)


@pytest.fixture
def example_file(project_root: Path) -> Iterator[Path]:
    """A graph file in haybale-example's example folder, removed afterwards."""
    path = project_root / "examples" / "haybale-example" / f"test-{uuid.uuid4().hex[:8]}.haywire"
    BaseGraph(filestem=path.stem).save_to_file(str(path))
    yield path
    path.unlink(missing_ok=True)


def _store(entry: Any, value: VolumePath) -> Any:
    """Place List Files storing *value* as its folder; return the node."""
    lister: Any = entry.graph.create_node_wrapper(LIST_FILES, position=(0.0, 0.0))
    lister.node.ports["folder"].set_value(value)
    return lister.node


def test_saving_an_example_that_would_not_travel_notes_its_problems(haystack, example_file):
    entry = haystack.open_graph(example_file)
    _store(entry, VolumePath(PROJECT_KEY, "media"))

    assert haystack.save_graph(entry)

    assert any("media" in problem for problem in entry.example_problems)


def test_a_clean_save_clears_the_problems(haystack, example_file):
    entry = haystack.open_graph(example_file)
    lister = _store(entry, VolumePath(PROJECT_KEY, "media"))
    haystack.save_graph(entry)
    lister.ports["folder"].set_value(VolumePath(EXAMPLES_KEY, "haybale-example/assets"))

    assert haystack.save_graph(entry)

    assert entry.example_problems == []


def test_a_graph_outside_the_example_folders_is_not_checked(haystack, tmp_path):
    path = tmp_path / "graph.haywire"
    BaseGraph(filestem="graph").save_to_file(str(path))
    entry = haystack.open_graph(path)
    _store(entry, VolumePath(PROJECT_KEY, "media"))

    assert haystack.save_graph(entry)

    assert entry.example_problems == []
