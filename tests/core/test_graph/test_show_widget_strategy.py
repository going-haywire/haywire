"""ShowWidgetStrategy: whether a port's widget shows on the card, linked or not.

Covers:
- Per-direction defaults injected by as_inlet/as_outlet/as_config.
- should_show_widget() resolution for all four strategies against link state.
- The dynamic behavior: an inlet's widget hides once an edge is linked.
- A changed strategy survives a save and a reload of the graph.
- Linking and unlinking redraw both endpoints, without hiding a stronger reason.

The expected values come from ``docs/guides/ports.md`` (*The widget follows the link*:
an inlet's widget hides while an edge feeds it, an outlet shows none, a config always
shows), ADR 0003, and the docstring of ``ValidationManager._set_reason``.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from haywire.core.graph.base import BaseGraph
from haywire.core.graph.scheduler import SyncScheduler
from haywire.core.graph.types import ChangeReason, ValidationResult
from haywire.core.types.enums import ShowWidgetStrategy
from tests.conftest import make_edge, make_node
from tests.core.test_graph.graph_setup import HeldScheduler


def _create_two_nodes(graph: BaseGraph):
    from haybale_testing.nodes.testbed.edge_link_probe import EdgeLinkProbeNode

    key = EdgeLinkProbeNode.class_identity.registry_key
    node_a = make_node(graph, key, position=(100, 100))
    node_b = make_node(graph, key, position=(300, 100))
    return node_a, node_b


@pytest.mark.integration
class TestShowWidgetStrategyDefaults:
    """Per-direction defaults applied by the as_* factory methods."""

    def test_inlet_defaults_to_not_linked(self, graph_with_library_system: BaseGraph, library_system):
        node_a, _ = _create_two_nodes(graph_with_library_system)
        port = node_a.node.ports["bool_inlet"]
        assert port.show_widget == ShowWidgetStrategy.NOT_LINKED

    def test_outlet_defaults_to_never(self, graph_with_library_system: BaseGraph, library_system):
        node_a, _ = _create_two_nodes(graph_with_library_system)
        port = node_a.node.ports["bool_outlet"]
        assert port.show_widget == ShowWidgetStrategy.NEVER

    def test_config_defaults_to_always(self, graph_with_library_system: BaseGraph, library_system):
        from haywire.barn.builtin.types import FLOAT

        node_a, _ = _create_two_nodes(graph_with_library_system)
        node_a.node.add(FLOAT.as_config("gain", default=1.0))
        assert node_a.node.ports["gain"].show_widget == ShowWidgetStrategy.ALWAYS


@pytest.mark.integration
class TestShouldShowWidgetResolution:
    """should_show_widget() resolves the strategy against live link state."""

    def test_not_linked_shows_only_when_unlinked(self, graph_with_library_system: BaseGraph, library_system):
        graph = graph_with_library_system
        node_a, node_b = _create_two_nodes(graph)
        inlet = node_b.node.ports["bool_inlet"]
        inlet.show_widget = ShowWidgetStrategy.NOT_LINKED

        # Unlinked → widget shows.
        assert not inlet.is_linked()
        assert inlet.should_show_widget() is True

        # Link an edge → widget hides.
        make_edge(graph, node_a.node_id, "bool_outlet", node_b.node_id, "bool_inlet")
        assert inlet.is_linked()
        assert inlet.should_show_widget() is False

    def test_when_linked_shows_only_when_linked(self, graph_with_library_system: BaseGraph, library_system):
        graph = graph_with_library_system
        node_a, node_b = _create_two_nodes(graph)
        inlet = node_b.node.ports["bool_inlet"]
        inlet.show_widget = ShowWidgetStrategy.WHEN_LINKED

        assert inlet.should_show_widget() is False
        make_edge(graph, node_a.node_id, "bool_outlet", node_b.node_id, "bool_inlet")
        assert inlet.should_show_widget() is True

    def test_always_and_never_ignore_link_state(self, graph_with_library_system: BaseGraph, library_system):
        graph = graph_with_library_system
        node_a, node_b = _create_two_nodes(graph)
        inlet = node_b.node.ports["bool_inlet"]

        inlet.show_widget = ShowWidgetStrategy.ALWAYS
        assert inlet.should_show_widget() is True
        inlet.show_widget = ShowWidgetStrategy.NEVER
        assert inlet.should_show_widget() is False

        # Linking does not change either verdict.
        make_edge(graph, node_a.node_id, "bool_outlet", node_b.node_id, "bool_inlet")
        inlet.show_widget = ShowWidgetStrategy.ALWAYS
        assert inlet.should_show_widget() is True
        inlet.show_widget = ShowWidgetStrategy.NEVER
        assert inlet.should_show_widget() is False


@pytest.mark.integration
class TestShowWidgetStrategySerialization:
    """A strategy changed on a port is saved with the graph and comes back on load."""

    def test_an_override_survives_a_save_and_a_reload(self, graph_with_library_system: BaseGraph):
        node_a, _ = _create_two_nodes(graph_with_library_system)
        node_a.node.ports["bool_inlet"].show_widget = ShowWidgetStrategy.WHEN_LINKED

        reloaded = BaseGraph("Reloaded", validation_scheduler=SyncScheduler())
        try:
            assert reloaded.load_from_dict(graph_with_library_system.to_dict()) is True
            copy = reloaded.get_node_wrapper(node_a.node_id)
            assert copy is not None
            assert copy.node.ports["bool_inlet"].show_widget == ShowWidgetStrategy.WHEN_LINKED
        finally:
            reloaded.cleanup()


@pytest.mark.integration
class TestLinkChangeRequestsEndpointRedraw:
    """Linking/unlinking marks both endpoint nodes for redraw, so widget visibility
    re-resolves in the UI. The redraw is emitted by EdgeWrapper through the
    validator's dirty-mark pipeline.
    """

    def test_connecting_marks_both_endpoints_redraw(
        self, graph_with_library_system: BaseGraph, library_system
    ):
        graph = graph_with_library_system
        node_a, node_b = _create_two_nodes(graph)

        # Capture every node reason the validator emits from this point on.
        seen: dict[str, ChangeReason] = {}

        def capture(result):
            seen.update(result.nodes)

        graph.subscribe_to_validation(capture)
        try:
            make_edge(graph, node_a.node_id, "bool_outlet", node_b.node_id, "bool_inlet")
        finally:
            graph.unsubscribe_from_validation(capture)

        # Both endpoints were marked for redraw as a result of the link.
        assert seen.get(node_a.node_id) == ChangeReason.NODE_REDRAW_REQUESTED
        assert seen.get(node_b.node_id) == ChangeReason.NODE_REDRAW_REQUESTED

    def test_disconnecting_marks_both_endpoints_redraw(
        self, graph_with_library_system: BaseGraph, library_system
    ):
        graph = graph_with_library_system
        node_a, node_b = _create_two_nodes(graph)
        edge = make_edge(graph, node_a.node_id, "bool_outlet", node_b.node_id, "bool_inlet")

        seen: dict[str, ChangeReason] = {}

        def capture(result):
            seen.update(result.nodes)

        graph.subscribe_to_validation(capture)
        try:
            graph.remove_edge_wrapper(edge.edge_id)
        finally:
            graph.unsubscribe_from_validation(capture)

        # detach() runs during removal and requests the endpoint redraw; the node
        # ids survive detach, so both endpoints are still reachable.
        assert seen.get(node_a.node_id) == ChangeReason.NODE_REDRAW_REQUESTED
        assert seen.get(node_b.node_id) == ChangeReason.NODE_REDRAW_REQUESTED

    @pytest.fixture
    def held_graph(self, own_ambient_di) -> Iterator[BaseGraph]:
        """A graph whose clock never fires, so a node's add or removal and its link share one batch."""
        graph = BaseGraph("Held", validation_scheduler=HeldScheduler())
        yield graph
        graph.cleanup()

    def test_linking_a_node_added_in_the_same_batch_reports_it_added(self, held_graph: BaseGraph):
        """The endpoint redraw is emitted during a batch that also adds the node, as a paste does."""
        seen: list[ValidationResult] = []
        held_graph.subscribe_to_validation(seen.append)

        node_a, node_b = _create_two_nodes(held_graph)
        make_edge(held_graph, node_a.node_id, "bool_outlet", node_b.node_id, "bool_inlet")
        held_graph.force_validation()

        (result,) = seen
        assert result.nodes[node_a.node_id] is ChangeReason.NODE_ADDED
        assert result.nodes[node_b.node_id] is ChangeReason.NODE_ADDED

    def test_unlinking_a_node_removed_in_the_same_batch_reports_it_removed(self, held_graph: BaseGraph):
        """Edges first, then nodes, as ``BaseGraph.clear`` removes them: the redraw comes first."""
        node_a, node_b = _create_two_nodes(held_graph)
        edge = make_edge(held_graph, node_a.node_id, "bool_outlet", node_b.node_id, "bool_inlet")
        held_graph.force_validation()
        seen: list[ValidationResult] = []
        held_graph.subscribe_to_validation(seen.append)

        held_graph.remove_edge_wrapper(edge.edge_id)
        held_graph.remove_node_wrapper(node_a)
        held_graph.force_validation()

        (result,) = seen
        assert result.nodes[node_a.node_id] is ChangeReason.NODE_REMOVED
        assert result.nodes[node_b.node_id] is ChangeReason.NODE_REDRAW_REQUESTED
