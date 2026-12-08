"""A swinglet: one port that may be either end of an edge."""

from __future__ import annotations

import pytest

from haywire.core.types import DataPort
from tests.conftest import make_node


def _port(type_cls, port_type, **kwargs) -> DataPort:
    return DataPort(
        registry_id="p",
        registry_key=type_cls.class_identity.registry_key,
        label="P",
        id="p",
        type_cls=type_cls,
        port_type=port_type,
        **kwargs,
    )


@pytest.mark.integration
def test_a_swinglet_round_trips_through_a_save(graph_with_library_system):
    from haybale_testing.nodes.testbed.swinglet_probe import SwingletPassProbeNode
    from haywire.core.graph.base import BaseGraph
    from haywire.core.graph.scheduler import SyncScheduler

    graph = graph_with_library_system
    node = make_node(graph, SwingletPassProbeNode.class_identity.registry_key)
    loaded = BaseGraph(filestem="g2", validation_scheduler=SyncScheduler())
    assert loaded.load_from_dict(graph.to_dict(include_data=True)) is True
    wrapper = loaded.get_node_wrapper(node.node_id)
    assert wrapper is not None
    assert wrapper.node.ports["s"].is_swinglet()
