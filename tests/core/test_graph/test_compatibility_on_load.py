"""Integration: loading a graph applies Compatibility Warnings to node state.

The expected values come from the docstrings of ``CompatibilityWarning`` (a node saved with
the library *below* the warning's version triggers it; one with no component is
library-wide), ``BaseLibrary.compatibility_warnings`` (reset the node to re-derive it from
current code) and ``BaseGraph.request_node_rebuild``. Each
test authors the testing library's warning the way a library does, by what its
``compatibility_warnings`` returns, put back by ``monkeypatch`` after the test; the testing
library declares none of its own. Every graph is released after its test.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator

import pytest

from haywire.core.graph.base import BaseGraph
from haywire.core.graph.scheduler import SyncScheduler
from haywire.core.library.compatibility import CompatibilityWarning
from tests.conftest import make_node

pytestmark = pytest.mark.integration

_DISPLAY = "haybale-testing:node:DisplayProbeNode"


@pytest.fixture
def new_graph(own_ambient_di) -> Iterator[Callable[[str], BaseGraph]]:
    graphs: list[BaseGraph] = []

    def build(name: str) -> BaseGraph:
        graph = BaseGraph(filestem=name, validation_scheduler=SyncScheduler())
        graphs.append(graph)
        return graph

    yield build
    for graph in graphs:
        graph.cleanup()


@pytest.fixture
def warn(library_system, monkeypatch) -> Callable[[CompatibilityWarning], None]:
    """Have the testing library declare ``warning`` for the rest of the test."""

    def declare(warning: CompatibilityWarning) -> None:
        testing_lib = library_system.get_library_registry().get_library("haybale-testing")
        assert testing_lib is not None
        monkeypatch.setattr(
            type(testing_lib), "compatibility_warnings", lambda self: [warning], raising=False
        )

    return declare


def _reloaded(new_graph, saved_version: str) -> tuple[BaseGraph, str]:
    """Save a one-node graph as if the testing library had been ``saved_version``, and load it."""
    saved = new_graph("saved")
    node_id = make_node(saved, _DISPLAY, position=(100, 100)).node_id
    data = saved.to_dict(include_data=False)
    data["requires"]["haybale-testing"] = saved_version

    loaded = new_graph("loaded")
    assert loaded.load_from_dict(data) is True
    assert loaded.get_node_wrapper(node_id) is not None
    return loaded, node_id


def test_load_applies_node_compatibility_warning(new_graph, warn):
    warn(CompatibilityWarning(version="999.0.0", component=_DISPLAY, message="became author-declared"))

    graph, node_id = _reloaded(new_graph, "0.0.1")

    state = graph.get_node_wrapper(node_id).state  # type: ignore[union-attr]
    assert state.has_warning() is True
    assert any(w.kind == "compatibility" and "author-declared" in w.message for w in state.warnings)


@pytest.mark.parametrize("saved_version", ["0.0.2", "9.9.9"], ids=["at-the-version", "above-it"])
def test_load_does_not_warn_when_saved_version_current(new_graph, warn, saved_version):
    warn(CompatibilityWarning(version="0.0.2", component=_DISPLAY, message="x"))

    graph, node_id = _reloaded(new_graph, saved_version)

    assert graph.get_node_wrapper(node_id).state.has_warning() is False  # type: ignore[union-attr]


def test_library_wide_finding_lands_on_graph(new_graph, warn):
    warn(
        CompatibilityWarning(version="999.0.0", component=None, message="A library-wide convention changed.")
    )

    graph, node_id = _reloaded(new_graph, "0.0.1")

    # Library-wide finding stashed on the graph; node itself has no per-node badge.
    assert "A library-wide convention changed." in graph.library_compatibility_findings
    assert graph.get_node_wrapper(node_id).state.has_warning() is False  # type: ignore[union-attr]


def test_reset_clears_compatibility_warning(new_graph, warn):
    """Resetting a node rebuilds it from current code, so the advisory warning, derived from
    the saved file, must clear.
    """
    warn(CompatibilityWarning(version="999.0.0", component=_DISPLAY, message="strategy changed"))
    graph, node_id = _reloaded(new_graph, "0.0.1")
    assert graph.get_node_wrapper(node_id).state.has_warning() is True  # type: ignore[union-attr]

    graph.request_node_rebuild(node_id)

    assert graph.get_node_wrapper(node_id).state.has_warning() is False  # type: ignore[union-attr]
