"""Loading a graph whose file was saved against another declaration of a node's class."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from haywire.core.errors.ledger import ErrorLedger, get_error_ledger, set_error_ledger
from haywire.core.graph.base import BaseGraph
from haywire.core.graph.editor import Editor
from haywire.core.graph.scheduler import SyncScheduler
from haywire.core.undo.config import UndoConfig
from tests.conftest import make_node

pytestmark = pytest.mark.integration

_ADD = "haybale-testing:node:AddFloatProbeNode"


@pytest.fixture
def ledger():
    previous = get_error_ledger()
    fresh = ErrorLedger(max_entries=20)
    set_error_ledger(fresh)
    yield fresh
    set_error_ledger(previous)


def _graph(name: str = "g") -> BaseGraph:
    return BaseGraph(filestem=name, validation_scheduler=SyncScheduler())


def _saved_with_a_set_value() -> tuple[dict[str, Any], str]:
    """Return a saved one-node graph whose node has a value, a label and a position, and the node's id."""
    graph = _graph()
    wrapper = make_node(graph, _ADD, position=(120, 80))
    wrapper.node.ports["value_a"].set_value(4.5)
    wrapper.node.props.label = "Mine"
    return graph.to_dict(), wrapper.node_id


def _as_saved_against_other_code(saved: dict[str, Any]) -> dict[str, Any]:
    """Return *saved* as a file written when the class also declared a port ``gone``."""
    older = copy.deepcopy(saved)
    declaration = older["declarations"][_ADD]
    declaration["gone"] = copy.deepcopy(declaration["value_a"])
    declaration["gone"]["kwargs"]["id"] = "gone"
    return older


def _as_saved_against_conflicting_code(saved: dict[str, Any]) -> dict[str, Any]:
    """Return *saved* as a file written when the class did not declare ``value_b`` yet, while its
    nodes hold a port of that id: what the file says and what the code says cannot both stand.
    """
    older = _as_saved_against_other_code(saved)
    del older["declarations"][_ADD]["value_b"]
    return older


def _loaded(saved: dict[str, Any], node_id: str) -> tuple[BaseGraph, Any]:
    graph = _graph("loaded")
    assert graph.load_from_dict(saved) is True
    return graph, graph.node_wrappers[node_id]


def test_an_unchanged_declaration_loads_the_node_from_its_file(library_system, ledger):
    saved, node_id = _saved_with_a_set_value()

    _graph_, wrapper = _loaded(saved, node_id)

    assert wrapper.node.ports["value_a"].get_value() == 4.5
    assert wrapper.previous_setup is None
    assert ledger.query().total == 0


def test_a_changed_declaration_resets_the_node_and_keeps_its_setup(library_system, ledger):
    saved, node_id = _saved_with_a_set_value()
    older = _as_saved_against_conflicting_code(saved)

    _graph_, wrapper = _loaded(older, node_id)

    assert wrapper.node.ports["value_a"].get_value() != 4.5
    assert wrapper.node.props.label != "Mine"
    held = wrapper.previous_setup
    assert held is not None
    assert held["ports"]["value_a"]["field_data"] == {"value": 4.5}
    assert held["declared"] == older["declarations"][_ADD]
    assert [w.kind for w in wrapper.state.warnings] == ["previous_setup"]
    (entry,) = ledger.query().entries
    assert (entry.operation, entry.node_id) == ("Load graph", node_id)


def test_restore_puts_the_setup_on_the_ports_the_code_declares_now(library_system):
    saved, node_id = _saved_with_a_set_value()
    older = _as_saved_against_conflicting_code(saved)
    # The older file also holds the port the class has since dropped.
    node_ports = older["nodes"][node_id]["node_data"]["ports"]
    node_ports["gone"] = {
        "recipe": node_ports["value_a"]["recipe"],
        "kwargs": {"id": "gone", "port_type": "inlet"},
    }
    graph, wrapper = _loaded(older, node_id)
    editor = Editor(
        graph, library_system.get_node_factory(), undo_config=UndoConfig(enable_auto_grouping=False)
    )

    assert editor.apply_previous_setup([node_id]) is True
    graph._validation.force_immediate_validation()

    assert wrapper.node.ports["value_a"].get_value() == 4.5
    assert wrapper.node.props.label == "Mine"
    assert "gone" not in wrapper.node.ports
    assert wrapper.previous_setup is None


# ---------------------------------------------------------------------------
# A changed declaration the node's data does not conflict with
# ---------------------------------------------------------------------------


def test_a_node_keeps_its_setup_when_the_code_removed_a_port(library_system, ledger):
    saved, node_id = _saved_with_a_set_value()
    older = _as_saved_against_other_code(saved)
    node_ports = older["nodes"][node_id]["node_data"]["ports"]
    node_ports["gone"] = {"recipe": node_ports["value_a"]["recipe"], "kwargs": {"id": "gone"}}

    _graph_, wrapper = _loaded(older, node_id)

    assert wrapper.node.ports["value_a"].get_value() == 4.5
    assert wrapper.node.props.label == "Mine"
    assert "gone" not in wrapper.node.ports
    assert wrapper.previous_setup is None
    assert wrapper.state.warnings == []
    (entry,) = ledger.query().entries
    assert (entry.operation, entry.node_id, entry.severity.value) == ("Load graph", node_id, "info")
    assert entry.details["changed"] == "ports/gone (removed)"


def test_a_node_takes_a_changed_label_and_keeps_its_value(library_system, ledger):
    saved, node_id = _saved_with_a_set_value()
    saved["declarations"][_ADD]["value_a"]["kwargs"]["label"] = "Earlier label"

    _graph_, wrapper = _loaded(saved, node_id)

    assert wrapper.node.ports["value_a"].label == "Value A"
    assert wrapper.node.ports["value_a"].get_value() == 4.5
    assert wrapper.previous_setup is None
    (entry,) = ledger.query().entries
    assert entry.details["changed"] == "ports/value_a/label"


def test_a_label_the_user_changed_conflicts_with_a_label_the_code_changed(library_system):
    saved, node_id = _saved_with_a_set_value()
    saved["declarations"][_ADD]["value_a"]["kwargs"]["label"] = "Earlier label"
    saved["nodes"][node_id]["node_data"]["ports"]["value_a"]["kwargs"]["label"] = "My label"

    _graph_, wrapper = _loaded(saved, node_id)

    assert wrapper.node.ports["value_a"].label == "Value A"
    held = wrapper.previous_setup
    assert held is not None
    assert held["ports"]["value_a"]["kwargs"]["label"] == "My label"


def test_only_a_value_nobody_set_follows_a_changed_default(library_system):
    saved, node_id = _saved_with_a_set_value()
    for port_id in ("value_a", "value_b"):
        saved["declarations"][_ADD][port_id]["kwargs"]["default"] = {"value": 7.0}
    saved["nodes"][node_id]["node_data"]["ports"]["value_b"]["field_data"] = {"value": 7.0}

    _graph_, wrapper = _loaded(saved, node_id)

    assert wrapper.node.ports["value_a"].get_value() == 4.5
    assert wrapper.node.ports["value_b"].get_value() == 0.0
    assert wrapper.previous_setup is None


# ---------------------------------------------------------------------------
# A node whose init() declares something of its own
# ---------------------------------------------------------------------------

#: Its ``init()`` uses the node's id as the default of an outlet.
_OWN = "haybale-testing:node:RecordEventProbeNode"


def test_two_nodes_that_declare_their_own_default_load_unchanged(library_system, ledger):
    graph = _graph()
    first, second = make_node(graph, _OWN), make_node(graph, _OWN)
    assert first.node.saved_declaration != second.node.saved_declaration
    first.node.props.label = "First"
    second.node.props.label = "Second"

    saved = graph.to_dict()
    loaded = _graph("loaded")
    assert loaded.load_from_dict(saved) is True

    for wrapper in (first, second):
        same = loaded.node_wrappers[wrapper.node_id]
        assert same.previous_setup is None
        assert same.node.props.label == wrapper.node.props.label
    assert ledger.query().total == 0


def test_only_a_node_that_differs_from_its_class_entry_carries_its_declaration(library_system):
    graph = _graph()
    first, second = make_node(graph, _OWN), make_node(graph, _OWN)
    plain = make_node(graph, _ADD)

    nodes = graph.to_dict()["nodes"]

    carrying = [node_id for node_id, node in nodes.items() if "declared" in node["node_data"]]
    assert len(carrying) == 1
    assert carrying[0] in (first.node_id, second.node_id)
    assert "declared" not in nodes[plain.node_id]["node_data"]


def test_a_nodes_own_declaration_is_checked_like_the_class_entry(library_system):
    graph = _graph()
    first, second = make_node(graph, _OWN), make_node(graph, _OWN)
    for wrapper in (first, second):
        wrapper.node.props.label = "Mine"
    saved = graph.to_dict()
    (carrier,) = [n for n in saved["nodes"].values() if "declared" in n["node_data"]]
    # The node's own declaration lacks a port the node holds and the class declares: a conflict.
    del carrier["node_data"]["declared"]["triggered"]

    loaded = _graph("loaded")
    assert loaded.load_from_dict(saved) is True

    assert loaded.node_wrappers[carrier["node_id"]].previous_setup is not None
