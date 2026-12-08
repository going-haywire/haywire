"""Types declare a wire type, and every port derives its own from its type."""

from __future__ import annotations

import pytest

from haywire.core.types import WireRole
from haywire.core.types.wire import WILDCARD
from tests.conftest import make_node


def _id(wire) -> str:
    assert wire is not None
    return wire.id


@pytest.mark.unit
class TestTypesDeclare:
    def test_a_derived_type_inherits_its_parents_wire_type(self):
        from haywire.barn.builtin.types import FLOAT
        from haywire.barn.builtin.wires import DataWire
        from haywire.core.types import type as haywire_type

        @haywire_type(label="Derived")
        class Derived(FLOAT):
            """A FLOAT variant."""

        assert _id(Derived.class_identity.wire_type) == DataWire.id


@pytest.mark.integration
class TestPortsDerive:
    def test_a_bare_add_slot_is_the_wildcard_and_counts_as_dependent(self, graph_with_library_system):
        from haybale_testing.nodes.testbed.add_port_probe import AddPortProbeNode
        from haywire.barn.builtin.wires import DataWire

        node = make_node(graph_with_library_system, AddPortProbeNode.class_identity.registry_key).node
        bare = node.ports["add_out_0"]
        decided = node.ports["str_in_0"]

        assert bare.wire_type is None
        assert bare.wire_key == WILDCARD
        assert bare.is_dependent
        assert not bare.has_role(WireRole.DEPENDENT)
        assert _id(decided.wire_type) == DataWire.id
