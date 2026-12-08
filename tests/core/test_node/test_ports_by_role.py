"""Port queries by wire role, and the one check for control crossing a node."""

from __future__ import annotations

import pytest

from haywire.core.types import PortType, WireRole
from tests.conftest import make_node

pytestmark = pytest.mark.integration


def test_get_ports_by_role(graph_with_library_system):
    from haybale_testing.nodes.testbed.callback_emit_probe import CallbackEmitProbeNode

    node = make_node(graph_with_library_system, CallbackEmitProbeNode.class_identity.registry_key).node

    sequence = {p.id for p in node.get_ports(is_role=WireRole.SEQUENCE)}
    immediate = {p.id for p in node.get_ports(is_port_type=PortType.INLET, is_role=WireRole.IMMEDIATE)}

    assert sequence == {"execute", "exec"}
    assert immediate == {"edge_callback"}


def test_a_data_node_whose_only_outlet_is_a_bare_add_slot_is_valid(graph_with_library_system):
    from haybale_testing.nodes.testbed.add_port_probe import AddPortProbeNode

    wrapper = make_node(graph_with_library_system, AddPortProbeNode.class_identity.registry_key)
    graph_with_library_system.force_validation()

    assert wrapper.is_valid()
