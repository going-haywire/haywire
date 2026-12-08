"""GraphNode: binding a Subgraph, mirroring its interface, and the derived node type."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

import pytest

from haywire.core.graph.base import BaseGraph
from haywire.core.graph.scheduler import SyncScheduler
from haywire.core.graph.subgraph import SubgraphDefinition
from haywire.core.graph.subgraph_crossing import card_port_id
from haywire.core.node.node_wrapper import NodeWrapper
from haywire.core.types.enums import PortType

if TYPE_CHECKING:
    from haywire.barn.builtin.nodes.graph_node import GraphNode

pytestmark = pytest.mark.integration


def _definition(graph: BaseGraph, key: str = "sg_1", label: str = "Group") -> SubgraphDefinition:
    definition = SubgraphDefinition(key=key, label=label, validation_scheduler=SyncScheduler())
    return graph.add_subgraph(definition)


def _boundary(graph: BaseGraph, *, is_input: bool) -> NodeWrapper:
    from haywire.barn.builtin.nodes.subgraph_io import SubgraphInputNode, SubgraphOutputNode

    cls = SubgraphInputNode if is_input else SubgraphOutputNode
    wrapper = graph.create_node_wrapper(cls.class_identity.registry_key)
    assert wrapper is not None
    return wrapper


def _card(wrapper: NodeWrapper) -> GraphNode:
    """The wrapper's node, typed as the GraphNode it is."""
    return cast("GraphNode", wrapper.node)


def _graph_node(graph: BaseGraph, subgraph_key: str | None = None) -> NodeWrapper:
    """Create a Graph-node, optionally already bound through its store."""
    from haywire.barn.builtin.nodes.graph_node import SUBGRAPH_KEY, GraphNode

    node_data = {"store": {SUBGRAPH_KEY: subgraph_key}} if subgraph_key else None
    wrapper = graph.create_node_wrapper(
        GraphNode.class_identity.registry_key,
        node_data=node_data,
    )
    assert wrapper is not None
    return wrapper


def _is_slot(port) -> bool:
    """Whether ``port`` is a boundary node's growing slot."""
    from haywire.barn.builtin.types import ADD

    return port.type_cls is not None and issubclass(port.type_cls, ADD)


def _rendered(node) -> list[str]:
    """The card's pin ids in the order the skin draws them."""
    return [p.id for p in node.get_visible_ports() if p.has_pin() and p.is_inlet()]


def _stamp_data_interface(definition: SubgraphDefinition) -> tuple[NodeWrapper, NodeWrapper]:
    """Give the definition a data-only interface: one inlet in, one outlet out."""
    from haybale_testing.types.test_types import TEST_FLOAT

    input_node = _boundary(definition, is_input=True)
    output_node = _boundary(definition, is_input=False)

    with input_node.node.rejig():
        input_node.node.add(TEST_FLOAT.as_outlet("value", label="Value"))
    with output_node.node.rejig():
        output_node.node.add(TEST_FLOAT.as_inlet("result", label="Result"))

    return input_node, output_node


def _stamp_control_interface(definition: SubgraphDefinition) -> None:
    """Give the definition a control crossing on top of a data outlet."""
    from haybale_testing.types.test_types import TEST_FLOAT
    from haywire.barn.builtin.types import EXEC

    input_node = _boundary(definition, is_input=True)
    output_node = _boundary(definition, is_input=False)

    with input_node.node.rejig():
        input_node.node.add(EXEC.as_outlet("exec"))
    with output_node.node.rejig():
        output_node.node.add(EXEC.as_inlet("exec"))
        output_node.node.add(TEST_FLOAT.as_inlet("result"))


class TestBinding:
    def test_an_unbound_graph_node_resolves_no_definition(self, graph_with_library_system: BaseGraph):
        node = _card(_graph_node(graph_with_library_system))

        assert node.subgraph_key is None
        assert node.resolve_definition() is None

    def test_the_key_survives_a_round_trip(self, graph_with_library_system: BaseGraph):
        graph = graph_with_library_system
        definition = _definition(graph)
        _stamp_data_interface(definition)
        node = _graph_node(graph, subgraph_key=definition.key)

        data = graph.to_dict()
        restored = BaseGraph(filestem="restored", validation_scheduler=SyncScheduler())
        assert restored.load_from_dict(data) is True

        restored_node = restored.get_node_wrapper(node.node_id)
        assert restored_node is not None
        assert _card(restored_node).subgraph_key == definition.key
        assert _card(restored_node).resolve_definition() is restored.get_subgraph(definition.key)


class TestInterfaceMirroring:
    def test_the_card_mirrors_the_boundary_ports(self, graph_with_library_system: BaseGraph):
        graph = graph_with_library_system
        definition = _definition(graph)
        _stamp_data_interface(definition)

        node = _card(_graph_node(graph, subgraph_key=definition.key))

        inlets = node.get_ports(is_port_type=PortType.INLET, has_pin=True)
        outlets = node.get_ports(is_port_type=PortType.OUTLET, has_pin=True)

        assert [p.id for p in inlets] == ["in_value"]
        assert [p.id for p in outlets] == ["out_result"]

    def test_adding_a_boundary_port_reconciles_the_card(self, graph_with_library_system: BaseGraph):
        from haybale_testing.types.test_types import TEST_FLOAT

        graph = graph_with_library_system
        definition = _definition(graph)
        input_node, _ = _stamp_data_interface(definition)
        node = _card(_graph_node(graph, subgraph_key=definition.key))

        with input_node.node.rejig():
            input_node.node.add(TEST_FLOAT.as_outlet("value", label="Value"))
            input_node.node.add(TEST_FLOAT.as_outlet("gain", label="Gain"))

        node.reconcile_interface()

        assert {p.id for p in node.get_ports(is_port_type=PortType.INLET, has_pin=True)} == {
            "in_value",
            "in_gain",
        }

    def test_removing_a_boundary_port_leaves_its_edges_unlinked(self, graph_with_library_system: BaseGraph):
        from haybale_testing.nodes.testbed.edge_link_probe import EdgeLinkProbeNode
        from haybale_testing.types.test_types import TEST_FLOAT

        graph = graph_with_library_system
        definition = _definition(graph)
        input_node, _ = _stamp_data_interface(definition)
        with input_node.node.rejig():
            input_node.node.add(TEST_FLOAT.as_outlet("value"))
            input_node.node.add(TEST_FLOAT.as_outlet("gain"))

        card = _graph_node(graph, subgraph_key=definition.key)
        feeder = graph.create_node_wrapper(EdgeLinkProbeNode.class_identity.registry_key)
        assert feeder is not None

        kept = graph.create_edge_wrapper(feeder.node_id, "float_outlet", card.node_id, "in_value")
        orphaned = graph.create_edge_wrapper(feeder.node_id, "float_outlet", card.node_id, "in_gain")
        assert kept is not None
        assert orphaned is not None

        with input_node.node.rejig():
            input_node.node.add(TEST_FLOAT.as_outlet("value"))
        _card(card).reconcile_interface()
        graph.force_validation()

        # The pin is gone, but its edge stays in the graph — the canvas draws it
        # to the card's ghost pin, so the user can re-target it.
        assert "in_gain" not in _card(card).ports
        assert graph.get_edge_wrapper(kept.edge_id) is not None
        assert graph.get_edge_wrapper(orphaned.edge_id) is not None
        assert not orphaned.state.is_linked


class TestPinIdMapping:
    def test_the_mapping_is_invertible(self):
        from haywire.core.graph.subgraph_crossing import boundary_port_id, card_port_id

        for port_id in ("exec", "value", "in_x", "out_x", "in_in_x"):
            for is_inlet in (True, False):
                assert boundary_port_id(card_port_id(port_id, is_inlet=is_inlet)) == port_id

    def test_a_control_subgraph_gets_both_exec_pins(self, graph_with_library_system: BaseGraph):
        graph = graph_with_library_system
        definition = _definition(graph)
        _stamp_control_interface(definition)

        node = _card(_graph_node(graph, subgraph_key=definition.key))

        assert {p.id for p in node.get_ports(is_port_type=PortType.INLET, has_pin=True)} == {"in_exec"}
        assert {p.id for p in node.get_ports(is_port_type=PortType.OUTLET, has_pin=True)} == {
            "out_exec",
            "out_result",
        }


class TestDerivedNodeType:
    def test_a_control_crossing_makes_it_a_control_node(self, graph_with_library_system: BaseGraph):
        from haywire.core.node import NodeType

        graph = graph_with_library_system
        definition = _definition(graph)
        _stamp_control_interface(definition)
        node = _card(_graph_node(graph, subgraph_key=definition.key))

        assert NodeType.CONTROL in node.behavior.node_type
        assert node.behavior.is_control_node is True

    def test_a_data_typed_card_passes_structural_validation(self, graph_with_library_system: BaseGraph):
        graph = graph_with_library_system
        definition = _definition(graph)
        _stamp_data_interface(definition)
        card = _graph_node(graph, subgraph_key=definition.key)

        assert card.state.is_structural, card.state.error_structural


class TestInterfaceEditing:
    """Editing a boundary port, then reconciling.

    ``reconcile_interface()`` is the explicit call the editing path has to make;
    nothing observes a boundary port edit on its own — see the note in step 5 of
    the plan.
    """

    def test_the_cards_pin_order_is_its_own(self, graph_with_library_system: BaseGraph):
        """Reordering the interface does not disturb the card (ADR 0036).

        Port order is presentation, and the card is a node on the parent canvas,
        so how its pins are arranged there is the parent's business.
        """
        from haybale_testing.types.test_types import TEST_FLOAT

        graph = graph_with_library_system
        definition = _definition(graph)
        input_node, _ = _stamp_data_interface(definition)
        with input_node.node.rejig():
            input_node.node.add(TEST_FLOAT.as_outlet("alpha"))
            input_node.node.add(TEST_FLOAT.as_outlet("beta"))

        card = _card(_graph_node(graph, subgraph_key=definition.key))
        # get_ports is dict order; get_visible_ports is what the skin renders,
        # sorted by DataPort.order.
        assert _rendered(card) == ["in_alpha", "in_beta"]

        input_node.node.reorder_ports(["beta", "alpha"])
        card.reconcile_interface()

        assert _rendered(card) == ["in_alpha", "in_beta"]

    def test_a_card_reordered_by_the_user_survives_a_reconcile(self, graph_with_library_system: BaseGraph):
        from haybale_testing.types.test_types import TEST_FLOAT

        graph = graph_with_library_system
        definition = _definition(graph)
        input_node, _ = _stamp_data_interface(definition)
        with input_node.node.rejig():
            input_node.node.add(TEST_FLOAT.as_outlet("alpha"))
            input_node.node.add(TEST_FLOAT.as_outlet("beta"))

        card = _card(_graph_node(graph, subgraph_key=definition.key))
        card.reorder_ports(["in_beta", "in_alpha"])
        assert _rendered(card) == ["in_beta", "in_alpha"]

        card.reconcile_interface()

        assert _rendered(card) == ["in_beta", "in_alpha"]

    def test_reconciling_after_an_unrelated_inner_edit_leaves_the_pins_alone(
        self, graph_with_library_system: BaseGraph
    ):
        from haybale_testing.nodes.testbed.edge_link_probe import EdgeLinkProbeNode

        graph = graph_with_library_system
        definition = _definition(graph)
        _stamp_data_interface(definition)
        card = _card(_graph_node(graph, subgraph_key=definition.key))
        before = [p.id for p in card.get_ports(has_pin=True)]

        definition.create_node_wrapper(EdgeLinkProbeNode.class_identity.registry_key)
        card.reconcile_interface()

        assert [p.id for p in card.get_ports(has_pin=True)] == before


class TestNaming:
    """The card is what the user names, so its name is the Subgraph's name."""

    def test_renaming_the_card_renames_the_subgraph(self, graph_with_library_system: BaseGraph):
        graph = graph_with_library_system
        definition = _definition(graph, label="Group")
        node = _card(_graph_node(graph, definition.key))

        node.props.label = "Smoothing"

        assert definition.label == "Smoothing"


class TestDanglingSubgraphKey:
    """A card whose Subgraph is gone reports on the canvas, before any run."""

    def test_a_card_bound_to_a_missing_subgraph_is_invalid(self, graph_with_library_system: BaseGraph):
        wrapper = _graph_node(graph_with_library_system, subgraph_key="no_such_subgraph")

        ok, message, suggestions = graph_with_library_system._structural.validate_node(wrapper)

        assert not ok
        assert message is not None
        assert "no_such_subgraph" in message
        assert suggestions


class TestGrowingTheInterface:
    """A Subgraph gains and loses interface ports, and the card follows."""

    def test_the_card_follows_a_port_grown_inside_the_subgraph(self, graph_with_library_system: BaseGraph):
        """The watcher, end to end: no explicit reconcile_interface() call."""
        from haybale_testing.nodes.testbed.edge_link_probe import EdgeLinkProbeNode

        graph = graph_with_library_system
        definition = _definition(graph)
        input_node = _boundary(definition, is_input=True)
        _boundary(definition, is_input=False)
        card = _card(_graph_node(graph, subgraph_key=definition.key))
        assert [p.id for p in card.get_ports(has_pin=True)] == []

        # An interior node whose inlet the user drags onto the growing slot.
        interior = definition.create_node_wrapper(EdgeLinkProbeNode.class_identity.registry_key)
        assert interior is not None
        slot = next(p for p in input_node.node.get_all_ports() if _is_slot(p))
        definition.create_edge_wrapper(input_node.node_id, slot.id, interior.node_id, "float_inlet")
        definition.force_validation()

        # The slot is retyped in place, so the grown port keeps the slot's id —
        # the edge already attached to it survives that way.
        assert card_port_id(slot.id, is_inlet=True) in card.ports, "the grown port did not reach the card"
        assert card.ports[card_port_id(slot.id, is_inlet=True)].label == "Float Inlet"
