"""Opening a macro for editing, and entering a macro placement.

Entering a placement opens its live interior as a locked level that cannot be
unlocked. A Group's interior opens as an ordinary level. The macro document
opens for editing only when its library is editable (decision 18).
"""

from __future__ import annotations

import json
from typing import cast

import pytest

pytestmark = pytest.mark.integration

_INPUT = "haywire-core:node:SubgraphInputNode"
_OUTPUT = "haywire-core:node:SubgraphOutputNode"
_MACRO = "testlib:macro:Blur"


def _identity(folder_path):
    from haywire.core.library.identity import LibraryIdentity

    return LibraryIdentity(label="testlib", name="testlib", folder_path=folder_path, module_name="testlib")


def _document():
    return {
        "format_version": 1,
        "meta": {"values": {"description": ""}, "promoted": {}},
        "nodes": {
            "b_in": {"node_id": "b_in", "registry_key": _INPUT},
            "b_out": {"node_id": "b_out", "registry_key": _OUTPUT},
        },
        "edges": {},
        "variables": {},
        "props": {},
        "subgraphs": {},
    }


@pytest.fixture
def macro_file(tmp_path, library_system):
    path = tmp_path / "Blur.hwm"
    path.write_text(json.dumps(_document()))
    registry = library_system.get_macro_registry()
    identity = _identity(str(tmp_path))
    registry.add_folder(str(tmp_path), identity)
    try:
        yield path, registry
    finally:
        registry.remove_folder(str(tmp_path), identity)


def test_a_placement_reports_the_document_it_came_from(macro_file, graph_with_library_system):
    """'Edit Macro…' needs the file behind the card."""
    from haywire.core.macro.source import macro_source_path
    from tests.conftest import make_node

    path, _registry = macro_file
    card = make_node(graph_with_library_system, _MACRO)

    assert macro_source_path(card.node.wrapper.registry_key) == path


def test_a_macro_from_an_uninstalled_library_is_not_editable(library_system):
    """Decision 18: refuse with the reason rather than opening nothing."""
    from haywire.core.macro.source import macro_edit_refusal

    refusal = macro_edit_refusal("absent-lib:macro:Gone", library_system)

    assert refusal is not None
    assert "absent-lib" in refusal


def test_a_group_card_is_not_a_placement(graph_with_library_system):
    """A Group card is not a placement; its Subgraph opens as an ordinary level."""
    from haywire.barn.builtin.nodes.graph_node import GraphNode
    from haywire.core.graph.scheduler import SyncScheduler
    from haywire.core.graph.subgraph import SubgraphDefinition
    from haywire.core.macro.source import is_macro_placement
    from tests.conftest import make_node

    graph = graph_with_library_system
    graph.add_subgraph(SubgraphDefinition(key="g1", label="G", validation_scheduler=SyncScheduler()))
    card = make_node(graph, "haywire-core:node:GraphNode")
    cast(GraphNode, card.node).bind_subgraph("g1")

    assert is_macro_placement(card.node) is False
