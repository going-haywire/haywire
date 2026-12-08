"""Props-change → node-card redraw (NodeProperties.REDRAW_FIELDS).

NodeWrapper subscribes to the appearance-affecting props fields after each
build and requests a debounced redraw on change. Layout fields stay on the
NODE_MOVED path; graph-load restores never fire redraws.
"""

from __future__ import annotations

import importlib

import pytest

from haywire.core.graph.base import BaseGraph
from haywire.core.graph.types import ChangeReason, ValidationResult
from haywire.core.node.properties import NodeProperties


def _add_node(graph_obj: BaseGraph):
    from haybale_testing.nodes.testbed.print_probe import PrintProbeNode

    return graph_obj.create_node_wrapper(PrintProbeNode.class_identity.registry_key, position=(100, 100))


def _redraw_results(results: list[ValidationResult], node_id: str) -> list[ValidationResult]:
    """Results in which *node_id* was marked with NODE_REDRAW_REQUESTED."""
    return [r for r in results if r.nodes.get(node_id) == ChangeReason.NODE_REDRAW_REQUESTED]


@pytest.mark.integration
class TestPropsChangeTriggersRedraw:
    def test_every_redraw_field_fires(self, graph_with_library_system):
        graph_obj = graph_with_library_system
        wrapper = _add_node(graph_obj)
        values = {
            "collapsed": True,
            "locked": True,
            "skin": "some:skin:key",
            "stage_skin": "some:stage:skin",
            "layout_direction": "t2b",
            "comment": "hello",
            "label": "My Node",
        }
        assert set(values) == set(NodeProperties.REDRAW_FIELDS)

        for field_name, value in values.items():
            results: list[ValidationResult] = []
            graph_obj.subscribe_to_validation(results.append)
            setattr(wrapper.node.props, field_name, value)
            graph_obj.unsubscribe_from_validation(results.append)
            assert _redraw_results(results, wrapper.node_id), f"no redraw for '{field_name}'"

    def test_detail_change_does_not_redraw(self, graph_with_library_system):
        """NodeDetail stopped being a redraw field (2026-09 CSS-filter
        redesign) — a rank change is a class-attribute flip
        (UINode._apply_detail_attr), not a card rebuild.
        """
        graph_obj = graph_with_library_system
        wrapper = _add_node(graph_obj)

        results: list[ValidationResult] = []
        graph_obj.subscribe_to_validation(results.append)

        # Must differ from the resolved value or __set__ short-circuits on
        # equality and nothing fires either way — detail defaults to FULL.
        wrapper.node.props.detail = "pins"

        assert not _redraw_results(results, wrapper.node_id), (
            "detail rides the class-flip path and must not full-redraw"
        )

    def test_style_write_props_do_not_redraw(self, graph_with_library_system):
        """A colour or node-theme change restyles the host slot; it must not
        rebuild the card. This is the property that lets the properties panel
        keep focus while a colour is being edited.
        """
        graph_obj = graph_with_library_system
        wrapper = _add_node(graph_obj)

        results: list[ValidationResult] = []
        graph_obj.subscribe_to_validation(results.append)

        wrapper.node.props.color_override = "#ff0000ff"

        assert not _redraw_results(results, wrapper.node_id), (
            "color_override rides the style-write path and must not full-redraw"
        )

    def test_layout_prop_change_does_not_redraw(self, graph_with_library_system):
        graph_obj = graph_with_library_system
        wrapper = _add_node(graph_obj)

        results: list[ValidationResult] = []
        graph_obj.subscribe_to_validation(results.append)

        wrapper.node.props.posX = 500.0
        wrapper.node.props.width = 240.0

        assert not _redraw_results(results, wrapper.node_id), (
            "layout props ride the NODE_MOVED path and must not full-redraw"
        )

    def test_graph_load_does_not_fire_redraws(self, graph_with_library_system, library_system):
        graph_obj = graph_with_library_system
        wrapper = _add_node(graph_obj)
        wrapper.node.props.collapsed = True
        wrapper.node.props.color_override = "#00ff00ff"
        data = graph_obj.to_dict()

        from haywire.core.graph.scheduler import SyncScheduler

        g2 = BaseGraph(filestem="G2", validation_scheduler=SyncScheduler())
        results: list[ValidationResult] = []
        g2.subscribe_to_validation(results.append)
        assert g2.load_from_dict(data) is True

        loaded_id = next(iter(g2.node_wrappers))
        assert g2.node_wrappers[loaded_id].node.props.collapsed is True
        assert not _redraw_results(results, loaded_id), "restoring props at load must not request redraws"

    def test_resubscribe_on_same_instance_is_idempotent(self, graph_with_library_system):
        """An import-error rebuild keeps the old instance (build's _instantiate
        bails before swapping it), so _subscribe_props_redraw can run twice
        against the same bag. The bound-method callback must dedup.
        """
        graph_obj = graph_with_library_system
        wrapper = _add_node(graph_obj)

        wrapper._subscribe_props_redraw()  # second attach on the SAME instance

        results: list[ValidationResult] = []
        graph_obj.subscribe_to_validation(results.append)
        wrapper.node.props.locked = True

        assert len(_redraw_results(results, wrapper.node_id)) == 1, (
            "duplicate subscription would produce two redraw marks for one change"
        )

    def test_failed_build_still_subscribes(self, graph_with_library_system, monkeypatch):
        graph_obj = graph_with_library_system
        print_node_mod = importlib.import_module("haybale_testing.nodes.testbed.print_probe")
        monkeypatch.setattr(
            print_node_mod.PrintProbeNode, "on_testrun", lambda self: (False, "forced test failure")
        )

        wrapper = _add_node(graph_obj)
        assert wrapper.state.has_test_passed is False

        results: list[ValidationResult] = []
        graph_obj.subscribe_to_validation(results.append)
        # A REDRAW_FIELDS prop, deliberately: color_override rides the
        # style-write path and would prove nothing about the subscription.
        wrapper.node.props.comment = "edited after a failed build"

        assert _redraw_results(results, wrapper.node_id), (
            "a failed-build node's props edits must still refresh its (error) card"
        )
