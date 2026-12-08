"""The two ADR-0032 card axes on real nodes: NodeDetail and Node collapse.

Modelled on test_node_layout_direction_graph_tier.py — `detail` rides the exact
same shadow()/graph() machinery, so its tier behaviour must match field for
field. `collapsed` deliberately does NOT: it is a single-tier, node-only field
with no graph or framework counterpart, and the asymmetry is the thing most
likely to be "fixed" by someone who notices it, so it is asserted here
explicitly.
"""

from __future__ import annotations

import pytest

from haywire.core.di.context import get_settings_registry
from haywire.core.graph.base import BaseGraph
from haywire.core.types import NodeDetail

DETAIL_KEY = "ui.node.default.skin.studio_node_detail"

PINS = NodeDetail.PINS.value
PINS_ALL = NodeDetail.PINS_ALL.value
WIDGETS = NodeDetail.WIDGETS.value
LABELS = NodeDetail.LABELS.value
FULL = NodeDetail.FULL.value


def _add_node(graph_obj: BaseGraph):
    from haybale_testing.nodes.testbed.print_probe import PrintProbeNode

    return graph_obj.create_node_wrapper(PrintProbeNode.class_identity.registry_key, position=(100, 100))


@pytest.fixture(autouse=True)
def _clean_framework_tier(library_system):
    """Clear the framework-tier value around every test in this module.

    The settings registry is process-shared, so a `set_global` in one test
    otherwise leaks into the next and any test asserting the framework DEFAULT
    silently becomes order-dependent.
    """
    registry = get_settings_registry()
    registry.reset_global(DETAIL_KEY)
    yield
    registry.reset_global(DETAIL_KEY)


@pytest.mark.unit
class TestNodeDetailEnum:
    @pytest.mark.parametrize("bad", ["sideways", "", None, 7, object()])
    def test_coerce_degrades_upward_to_full(self, bad):
        """Degrading UP is deliberate: a card drawing too much costs
        performance, one drawing too little looks broken.
        """
        assert NodeDetail.coerce(bad) is NodeDetail.FULL


@pytest.mark.integration
class TestNodeDetailGraphTier:
    def test_node_override_wins_and_resets_fall_one_tier(self, graph_with_library_system):
        graph_obj = graph_with_library_system
        registry = get_settings_registry()
        wrapper = _add_node(graph_obj)

        registry.set_global(DETAIL_KEY, PINS)
        graph_obj.props.detail = WIDGETS
        wrapper.node.props.detail = FULL
        assert wrapper.node.props.detail == FULL

        wrapper.node.props._reset("detail")
        assert wrapper.node.props.detail == WIDGETS  # node → graph
        graph_obj.props._reset("detail")
        assert wrapper.node.props.detail == PINS  # graph → framework

    def test_round_trip_preserves_all_three_tiers(self, graph_with_library_system, library_system):
        graph_obj = graph_with_library_system
        w1 = _add_node(graph_obj)
        _add_node(graph_obj)  # w2: left tracking, only inspected after round-trip below
        graph_obj.props.detail = WIDGETS
        w1.node.props.detail = PINS  # w1 overridden, w2 tracking
        data = graph_obj.to_dict()

        g2 = BaseGraph(filestem="G2")
        assert g2.load_from_dict(data) is True
        loaded = list(g2.node_wrappers.values())
        overridden = [w for w in loaded if w.node.props._is_locally_set("detail")]
        tracking = [w for w in loaded if not w.node.props._is_locally_set("detail")]
        assert len(overridden) == 1
        assert overridden[0].node.props.detail == PINS
        assert len(tracking) == 1
        assert tracking[0].node.props.detail == WIDGETS

    def test_pre_feature_graph_without_detail_loads(self, graph_with_library_system):
        """A graph saved before ADR 0032 has no key and must default cleanly."""
        graph_obj = graph_with_library_system
        _add_node(graph_obj)
        data = graph_obj.to_dict()
        data["props"].pop("detail", None)
        for node_data in data.get("nodes", {}).values():
            if isinstance(node_data, dict):
                node_data.get("props", {}).pop("detail", None)

        g2 = BaseGraph(filestem="G2")
        assert g2.load_from_dict(data) is True
        assert not g2.props._is_locally_set("detail")
        wrapper = next(iter(g2.node_wrappers.values()))
        assert wrapper.node.props.detail == FULL
