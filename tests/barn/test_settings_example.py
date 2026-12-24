"""The settings canon's example: own fields, a mirror of a library setting, a worker reading both."""

from __future__ import annotations

from typing import Any, cast

import pytest

from haywire.core.graph.base import BaseGraph
from tests.conftest import make_edge, make_node, run_frame

pytestmark = pytest.mark.integration

_KEY = "haybale-testing:node:SettingsExampleNode"


def _node(graph: BaseGraph) -> Any:
    return cast(Any, make_node(graph, _KEY).node)


def _result(node: Any, value: float) -> float:
    node.worker(None, value=value)
    return node.ports["result"].get_value()


def test_fields_start_at_their_defaults_and_save_nothing(graph_with_library_system) -> None:
    node = _node(graph_with_library_system)

    assert (node.scale.factor, node.scale.mode) == (2.0, "multiply")
    assert not node.scale._is_locally_set("factor")
    assert node.scale._to_dict()["values"] == {}


def test_a_value_set_on_the_node_is_saved_and_a_reset_drops_it(graph_with_library_system) -> None:
    node = _node(graph_with_library_system)

    node.scale.factor = 3.0
    assert node.scale._to_dict()["values"] == {"factor": 3.0}

    node.scale._reset("factor")
    assert node.scale.factor == 2.0
    assert not node.scale._is_locally_set("factor")


def test_the_mirror_follows_the_library_setting_until_set_on_the_node(graph_with_library_system) -> None:
    # Imported here: at module level pytest would try to collect it as a test class.
    from haybale_testing.settings.testing import TestingSettings

    node = _node(graph_with_library_system)
    library_value = TestingSettings().default_enabled

    assert node.scale.enabled == library_value

    node.scale.enabled = not library_value
    assert node.scale.enabled == (not library_value)

    node.scale._reset("enabled")
    assert node.scale.enabled == library_value


def test_the_worker_reads_the_settings(graph_with_library_system) -> None:
    node = _node(graph_with_library_system)
    node.scale.enabled = True

    assert _result(node, 1.5) == 3.0
    node.scale.mode = "add"
    assert _result(node, 1.5) == 3.5
    node.scale.enabled = False
    assert _result(node, 1.5) == 1.5


def test_a_settings_write_makes_the_node_run_again(graph_with_library_system) -> None:
    """A settings write dirties no port (#290): the node's subscription is what makes it run again."""
    from haybale_testing.nodes.testbed.begin_play_probe import BeginPlayProbeNode
    from haybale_testing.nodes.testbed.print_probe import PrintProbeNode

    graph = graph_with_library_system
    begin = make_node(graph, BeginPlayProbeNode.class_identity.registry_key)
    printer = make_node(graph, PrintProbeNode.class_identity.registry_key)
    wrapper = make_node(graph, _KEY)
    node = cast(Any, wrapper.node)
    make_edge(graph, begin.node_id, "exec", printer.node_id, "exec")
    make_edge(graph, wrapper.node_id, "result", printer.node_id, "message")
    graph.force_validation()
    node.scale.enabled = True
    node.ports["value"].set_value(1.5)

    run_frame(graph)
    assert node.ports["result"].get_value() == 3.0

    node.scale.factor = 3.0
    run_frame(graph)
    assert node.ports["result"].get_value() == 4.5
