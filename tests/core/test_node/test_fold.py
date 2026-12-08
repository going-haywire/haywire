"""fold() mints one container port: no pin, no widget, state persists.

``FoldProbeNode`` carries three sibling folds — ``solver`` (config),
``inputs`` (inlet) and ``advanced`` (config, starts closed) — so one built
node covers the lane, pin and open-state cases. The three raising cases each
need their own node: ``init()`` aborts at the first raise, so a node that
fails cannot also serve as the happy path.
"""

from __future__ import annotations

import pytest

# Integration: building a node with real ports needs the library system.
pytestmark = pytest.mark.integration


def _make_probe(graph, position=(100.0, 100.0)):
    from haybale_testing.nodes.testbed.fold_probe import FoldProbeNode

    wrapper = graph.create_node_wrapper(FoldProbeNode.class_identity.registry_key, position=position)
    assert wrapper is not None, "node creation failed"
    return wrapper.node


def _build(graph, node_cls, position=(100.0, 100.0)):
    """Build a probe whose init() raises, returning its recorded error.

    NodeWrapper.build() records an init() failure on the wrapper rather than
    propagating it, so a raise is asserted here and not with pytest.raises.
    """
    wrapper = graph.create_node_wrapper(node_cls.class_identity.registry_key, position=position)
    assert wrapper is not None, "node creation failed"
    error = wrapper.state.error_initialize
    assert error is not None, "expected init() to fail"
    assert isinstance(error.original_exception, ValueError)
    return error.original_exception


def test_fold_mints_a_port_with_no_pin(graph_with_library_system) -> None:
    probe = _make_probe(graph_with_library_system)
    fold = probe.ports["solver"]
    assert fold.has_pin() is False
    assert fold.is_config() is True


def test_a_fold_saved_without_a_widget_loads_with_the_fold_widget(graph_with_library_system) -> None:
    from haywire.barn.builtin.widget_keys import FOLD_WIDGET
    from haywire.core.types.port import DataPort

    probe = _make_probe(graph_with_library_system)
    spec = probe.ports["advanced"].to_dict()
    spec["kwargs"].pop("widget_key", None)
    spec["kwargs"].pop("widget_config", None)

    loaded = DataPort.from_spec(spec, probe._type_registry, probe.wrapper, probe)

    assert loaded.widget_key == FOLD_WIDGET
    assert loaded.widget_config["properties"]["text"] == "Advanced"


def _registered_probe(library_system):
    from haybale_testing.nodes.testbed.fold_probe import FoldProbeNode
    from haywire.core.graph.base import BaseGraph
    from haywire.core.graph.scheduler import ThreadingTimerScheduler

    graph = BaseGraph(
        filestem="folds", validation_scheduler=ThreadingTimerScheduler(), validation_delay_ms=60_000
    )
    wrapper = graph.create_node_wrapper(FoldProbeNode.class_identity.registry_key, position=(0.0, 0.0))
    assert wrapper is not None
    graph._validation.force_immediate_validation()
    return graph, wrapper


def test_a_fold_value_change_requests_a_redraw(library_system) -> None:
    from haywire.core.graph.types import ChangeReason

    graph, wrapper = _registered_probe(library_system)
    try:
        wrapper.node.ports["solver"].set_value(False)
        result = graph._validation.force_immediate_validation()
        assert result is not None
        assert result.nodes.get(wrapper.node_id) is ChangeReason.NODE_REDRAW_REQUESTED
    finally:
        graph._validation.clear()
        graph.cleanup()


def test_a_rejigged_fold_redraws_once(library_system) -> None:
    from unittest.mock import patch

    from haywire.barn.builtin.types import FLOAT

    graph, wrapper = _registered_probe(library_system)
    node = wrapper.node
    try:
        with node.rejig(include=["advanced", "epsilon"]):
            with node.fold("Advanced", default=False):
                node.add(FLOAT.as_config("epsilon", default=1e-6))
        with patch.object(wrapper, "redraw") as redraw:
            node.ports["advanced"].set_value(True)
        assert redraw.call_count == 1
    finally:
        graph._validation.clear()
        graph.cleanup()


def test_a_closed_fold_hides_its_children(graph_with_library_system) -> None:
    """get_visible_ports() drops a closed fold's children, keeping the fold."""
    probe = _make_probe(graph_with_library_system)
    visible = {p.id for p in probe.get_visible_ports()}
    assert "epsilon" not in visible
    assert "advanced" in visible
    assert "substeps" in visible, "an open fold's child stays visible"


def test_mixing_directions_in_one_fold_raises(graph_with_library_system) -> None:
    from haybale_testing.nodes.testbed.mixed_fold_probe import MixedFoldProbeNode

    error = _build(graph_with_library_system, MixedFoldProbeNode)
    assert isinstance(error, ValueError)


def test_a_fold_inside_a_fold_raises(graph_with_library_system) -> None:
    """A fold holds ports, not other folds."""
    from haybale_testing.nodes.testbed.nested_fold_probe import NestedFoldProbeNode

    error = _build(graph_with_library_system, NestedFoldProbeNode)
    assert isinstance(error, ValueError)
