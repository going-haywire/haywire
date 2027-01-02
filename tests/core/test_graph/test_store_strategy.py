"""Tests for StoreStrategy.should_store and the node-set gate on what a port saves.

Covers:
- The pure truth table of StoreStrategy.should_store across every flag and state
  (the OR semantics promised by the enum docstring — each flag only stores when
  its matching state holds, NEVER/NONE never store, ALWAYS always stores).
- A strategy survives a save and a reload of the graph as a ``StoreStrategy``.
- ``NODE_SET`` saves what the node wrote: ``out()`` to an outlet, never a widget's
  or an edge's write to an inlet.

The expected values come from the docstrings of ``StoreStrategy`` ("A port saves only its
own value, never what an edge delivers") and ``should_store``, ``DataPort.set_value`` (an
own write to an inlet is never the node's; an edge's write leaves the node-set mark as it
is) and ``DataPort.to_dict`` (the value is included where the strategy saves it).
"""

from __future__ import annotations

import json

import pytest

from haywire.core.graph.base import BaseGraph
from haywire.core.graph.scheduler import SyncScheduler
from haywire.core.types.enums import StoreStrategy
from tests.conftest import make_edge


@pytest.mark.unit
class TestShouldStore:
    """Pure truth table — no port needed."""

    def test_never_and_none_never_store(self):
        for ss in (StoreStrategy.NEVER, StoreStrategy.NONE):
            assert ss.should_store(has_widget=True, node_set=True) is False, f"{ss!r} must never store"

    def test_always_always_stores(self):
        assert StoreStrategy.ALWAYS.should_store(has_widget=False, node_set=False) is True

    def test_always_saved_as_14_still_always_stores(self):
        # Graphs saved before WHEN_LINKED was removed hold ALWAYS as 14 (2|4|8).
        assert StoreStrategy(14).should_store(has_widget=False, node_set=False) is True

    def test_has_widget_only_stores_with_widget(self):
        ss = StoreStrategy.HAS_WIDGET
        assert ss.should_store(has_widget=True, node_set=False) is True
        assert ss.should_store(has_widget=False, node_set=False) is False

    def test_node_set_only_stores_when_node_set(self):
        ss = StoreStrategy.NODE_SET
        assert ss.should_store(has_widget=False, node_set=True) is True
        assert ss.should_store(has_widget=False, node_set=False) is False

    def test_combined_flags_or_their_states(self):
        ss = StoreStrategy.HAS_WIDGET | StoreStrategy.NODE_SET
        assert ss.should_store(has_widget=True, node_set=False) is True
        assert ss.should_store(has_widget=False, node_set=True) is True
        assert ss.should_store(has_widget=False, node_set=False) is False


def _create_two_nodes(graph: BaseGraph):
    from haybale_testing.nodes.testbed.edge_link_probe import EdgeLinkProbeNode

    key = EdgeLinkProbeNode.class_identity.registry_key
    node_a = graph.create_node_wrapper(key, position=(100, 100))
    node_b = graph.create_node_wrapper(key, position=(300, 100))
    return node_a, node_b


@pytest.mark.integration
class TestStoreStrategyRoundTrip:
    """store_strategy must survive a save and a reload as a StoreStrategy enum.

    Regression: from_spec reconstructed port_type/show_widget but not
    store_strategy, so a loaded (or pasted) port carried a plain int. The next
    save then crashed on `int.should_store(...)` (copy/paste of a node blew up
    with "'int' object has no attribute 'should_store'").
    """

    def test_store_strategy_survives_a_save_and_a_reload(self, graph_with_library_system: BaseGraph):
        node_a, _ = _create_two_nodes(graph_with_library_system)
        # A non-default, OR-combining strategy, so a reload that demoted it to int changes behaviour.
        combined = StoreStrategy.HAS_WIDGET | StoreStrategy.NODE_SET
        node_a.node.ports["bool_inlet"].store_strategy = combined

        # Through JSON, as a file or the clipboard carries it: the IntFlag becomes a plain int.
        saved = json.loads(json.dumps(graph_with_library_system.to_dict()))

        reloaded = BaseGraph("Reloaded", validation_scheduler=SyncScheduler())
        try:
            assert reloaded.load_from_dict(saved) is True
            copy = reloaded.get_node_wrapper(node_a.node_id)
            assert copy is not None
            port = copy.node.ports["bool_inlet"]
            assert isinstance(port.store_strategy, StoreStrategy)
            assert port.store_strategy == combined
            # Saving again is what raised "'int' object has no attribute 'should_store'".
            assert node_a.node_id in reloaded.to_dict()["nodes"]
        finally:
            reloaded.cleanup()


def _saves_a_value(port) -> bool:
    return "field_data" in port.to_dict(include_data=True)


@pytest.mark.integration
class TestNodeSetIsWhatTheNodeWrote:
    """With ``NODE_SET`` alone a port saves its value only once the node wrote it."""

    def test_an_outlet_the_node_wrote_saves_its_value(self, graph_with_library_system: BaseGraph):
        node_a, _ = _create_two_nodes(graph_with_library_system)
        outlet = node_a.node.ports["bool_outlet"]
        outlet.store_strategy = StoreStrategy.NODE_SET
        assert not _saves_a_value(outlet)

        node_a.node.out("bool_outlet", True)

        assert _saves_a_value(outlet)

    def test_a_widget_write_to_an_inlet_is_not_the_nodes(self, graph_with_library_system: BaseGraph):
        node_a, _ = _create_two_nodes(graph_with_library_system)
        inlet = node_a.node.ports["bool_inlet"]
        inlet.store_strategy = StoreStrategy.NODE_SET

        inlet.set_value(True)

        assert not _saves_a_value(inlet)

    def test_an_edge_write_to_an_inlet_is_not_the_nodes(self, graph_with_library_system: BaseGraph):
        graph = graph_with_library_system
        node_a, node_b = _create_two_nodes(graph)
        make_edge(graph, node_a.node_id, "bool_outlet", node_b.node_id, "bool_inlet")
        inlet = node_b.node.ports["bool_inlet"]
        inlet.store_strategy = StoreStrategy.NODE_SET

        node_a.node.out("bool_outlet", True)

        assert inlet.get_value() is True  # the edge delivered it
        assert not _saves_a_value(inlet)
