"""framework < graph < node skin chain on real nodes."""

from __future__ import annotations

import pytest

from haywire.core.graph.base import BaseGraph

SKIN_KEY = "ui.node.default.skin.studio_skin"


def _add_node(graph_obj: BaseGraph):
    from haybale_testing.nodes.testbed.print_probe import PrintProbeNode

    return graph_obj.create_node_wrapper(PrintProbeNode.class_identity.registry_key, position=(100, 100))


@pytest.mark.integration
class TestNodeSkinGraphTier:
    def test_pre_feature_graph_without_props_block_loads(self, graph_with_library_system):
        graph_obj = graph_with_library_system
        _add_node(graph_obj)
        data = graph_obj.to_dict()
        del data["props"]  # simulate old file
        g2 = BaseGraph(filestem="G2")
        assert g2.load_from_dict(data) is True
        assert not g2.props._is_locally_set("default_skin")
        assert len(g2.node_wrappers) == 1

    def test_skin_promotion_still_works(self, graph_with_library_system):
        from haywire.core.types.enums import PortType

        graph_obj = graph_with_library_system
        wrapper = _add_node(graph_obj)
        wrapper.node.props._promote("skin", PortType.INLET)
        assert wrapper.node.props._is_promoted("skin")
        wrapper.node.props._demote("skin")
        assert not wrapper.node.props._is_promoted("skin")
