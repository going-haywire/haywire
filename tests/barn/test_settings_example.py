"""The settings canon's example: own fields, a mirror of a library setting, a worker reading both."""

from __future__ import annotations

from typing import Any, cast

import pytest

from haywire.core.graph.base import BaseGraph
from tests.conftest import make_node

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
