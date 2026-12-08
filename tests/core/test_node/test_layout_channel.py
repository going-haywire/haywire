"""LayoutChannel: which props fields a canvas lays a node out with."""

from __future__ import annotations

import copy

import pytest

from haywire.core.node.layout import LayoutChannel, position_of, with_position

SWAPPED = LayoutChannel(
    "swapped", x="posY", y="posX", width="height", height="width", size_adapt="size_adapt", z="z"
)


def _node(values: dict | None = None) -> dict:
    return {
        "node_id": "n1",
        "node_data": {"props": {"values": dict(values or {}), "other": 1}, "store": {"k": "v"}},
    }


def test_position_of_reads_props_values():
    assert position_of(_node({"posX": 12.5, "posY": 3})) == (12.5, 3.0)


def test_position_of_reads_a_missing_field_as_zero():
    assert position_of(_node({"posY": 7.0})) == (0.0, 7.0)
    assert position_of({"node_id": "n1"}) == (0.0, 0.0)
    assert position_of({"node_data": {}}) == (0.0, 0.0)
    assert position_of({"node_data": {"props": {}}}) == (0.0, 0.0)


def test_with_position_copies():
    original = _node({"width": 300})
    snapshot = copy.deepcopy(original["node_data"])
    result = with_position(original["node_data"], 1.0, 2.0)
    assert original["node_data"] == snapshot
    assert result["props"]["values"] == {"width": 300, "posX": 1.0, "posY": 2.0}
    assert result["props"]["other"] == 1
    assert result["store"] == {"k": "v"}


@pytest.mark.integration
@pytest.mark.parametrize("pos", [(0.0, 0.0), (120.5, 40.0)])
def test_position_of_matches_a_real_serialization(graph_with_library_system, pos):
    from haybale_testing.nodes.testbed.print_probe import PrintProbeNode

    wrapper = graph_with_library_system.create_node_wrapper(
        PrintProbeNode.class_identity.registry_key, position=(5, 5)
    )
    wrapper.node.props.set_position(pos)
    assert position_of(wrapper.serialize()) == pos
