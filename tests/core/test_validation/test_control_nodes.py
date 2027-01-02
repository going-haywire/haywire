"""A control node needs a control or callback inlet and outlet (#767).

The rule is ``NodeType``'s docstring; the nodes in ``control_shapes`` each carry one
shape, registered through a library folder as a library's nodes are.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from haywire.core.graph.base import BaseGraph
from haywire.core.library.identity import LibraryIdentity
from haywire.core.node import BaseNode, NodeType
from tests.conftest import make_node
from tests.core.test_validation.control_shapes import shapes

pytestmark = pytest.mark.integration

_FOLDER = Path(shapes.__file__).parent


@pytest.fixture
def graph(graph_with_library_system: BaseGraph, library_system) -> Iterator[BaseGraph]:
    identity = LibraryIdentity(
        label="Control Shapes",
        name="control-shapes",
        folder_path=str(_FOLDER),
        module_name="tests.core.test_validation.control_shapes",
    )
    registry = library_system.get_node_registry()
    registry.add_folder(str(_FOLDER), identity)
    yield graph_with_library_system
    graph_with_library_system.cleanup()
    registry.remove_folder(str(_FOLDER), identity)


def _structural(graph: BaseGraph, cls: type[BaseNode]) -> bool:
    wrapper = make_node(graph, cls.class_identity.registry_key)
    graph.force_validation()
    return wrapper.state.is_structural


def test_a_control_node_with_a_control_inlet_and_outlet_is_valid(graph: BaseGraph):
    assert _structural(graph, shapes.PassingNode)


def test_a_control_node_without_a_control_inlet_is_invalid(graph: BaseGraph):
    assert not _structural(graph, shapes.NoInletNode)


def test_a_control_node_without_a_control_outlet_is_invalid(graph: BaseGraph):
    assert not _structural(graph, shapes.NoOutletNode)


def test_callback_ports_stand_for_the_control_ports(graph: BaseGraph):
    assert _structural(graph, shapes.CallbackRelayNode)


def test_every_shipped_control_node_is_valid(graph_with_library_system: BaseGraph, library_system):
    """Every plain CONTROL node the barn and the packages register passes the rule.

    EVENT, OUTPUT and LOOPBACK carry the CONTROL bit and keep rules of their own; the
    frozen ``BenchBareNode`` and ``BenchSinkNode`` predate the rule and stay as they are.
    """
    registry = library_system.get_node_registry()
    frozen = {"haybale-testing:node:BenchBareNode", "haybale-testing:node:BenchSinkNode"}
    checked, invalid = [], []
    for key in sorted(set(registry.list_names()) - frozen):
        wrapper = make_node(graph_with_library_system, key)
        if wrapper.node.behavior.node_type is not NodeType.CONTROL:
            continue
        graph_with_library_system.force_validation()
        checked.append(key)
        if not wrapper.state.is_structural:
            invalid.append(key)
    assert "haybale-core:node:ControlSwitchNode" in checked
    assert invalid == []
