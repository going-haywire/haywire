"""Unit tests for NodeInstanceInspector against real, library-loaded node instances."""

from __future__ import annotations

import pytest

from haywire.core.node.inspector import NodeInstanceInspector


@pytest.mark.integration
@pytest.mark.core
def test_ports_report_config_direction_distinctly(graph_with_library_system):
    """A CONFIG port must report 'config', not be collapsed into 'outlet'.

    PerformanceProbeNode declares exec (inlet), port_count (INT config), and
    trigger (outlet) — one of each direction.
    """
    graph = graph_with_library_system
    wrapper = graph.create_node_wrapper("haybale-testing:node:PerformanceProbeNode", position=(0, 0))
    inspector = NodeInstanceInspector(wrapper.node)

    by_id = {p.id: p.direction for p in inspector.ports()}
    assert by_id["exec"] == "inlet"
    assert by_id["port_count"] == "config"  # regression guard: was mislabeled "outlet"
    assert by_id["trigger"] == "outlet"
