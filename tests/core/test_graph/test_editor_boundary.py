"""A failing Editor write reaches the error ledger and returns ``False``; a refusal does not.

The expected values come from the docstrings of ``Editor._report_apply_failure`` ("Record a
failed edit in the error ledger; a ``Refusal`` is not recorded"), ``Editor._apply_value``
and ``HistoryManager.add_action`` (``False`` if its execution raised; the failure is recorded,
a ``Refusal`` is not). Each write goes through a public verb of the ``Editor``: a recorded
edit (``set_port_hidden``), an unrecorded value write (``set_property(record=False)``, a
widget's tick) and a reset. The fault is injected with ``monkeypatch`` into the real action
the verb builds, since no real action of these verbs fails on a node that exists.
"""

from __future__ import annotations

import pytest

from haywire.core.errors import Refusal
from haywire.core.errors.ledger import ErrorLedger, get_error_ledger, set_error_ledger
from haywire.core.graph.editor import Editor
from haywire.core.undo.actions import graph_actions
from tests.conftest import make_node

pytestmark = pytest.mark.integration

_ADD = "haybale-testing:node:AddFloatProbeNode"


@pytest.fixture
def ledger():
    previous = get_error_ledger()
    fresh = ErrorLedger(max_entries=5)
    set_error_ledger(fresh)
    yield fresh
    set_error_ledger(previous)


@pytest.fixture
def editor(graph_with_library_system, library_system):
    return Editor(graph_with_library_system, library_system.get_node_factory())


@pytest.fixture
def node_id(editor, ledger) -> str:
    """A node of the editor's graph, made before the ledger starts counting."""
    wrapper = make_node(editor.graph, _ADD)
    ledger.clear()
    return wrapper.node_id


def _raising(error: Exception):
    def execute(self) -> None:
        raise error

    return execute


def test_a_failing_recorded_edit_is_recorded_and_returns_false(ledger, editor, node_id, monkeypatch):
    monkeypatch.setattr(graph_actions.SetPortHiddenAction, "execute", _raising(KeyError("gone")))

    assert editor.set_port_hidden(node_id, "value_a", True) is False

    (entry,) = ledger.query().entries
    assert entry.operation == "Apply edit"
    assert entry.graph_id == editor.graph.graph_id
    assert editor.can_undo() is False


def test_a_refused_recorded_edit_returns_false_unrecorded(ledger, editor, node_id, monkeypatch):
    monkeypatch.setattr(graph_actions.SetPortHiddenAction, "execute", _raising(Refusal("stale")))

    assert editor.set_port_hidden(node_id, "value_a", True) is False

    assert ledger.query().total == 0


def test_a_failing_unrecorded_value_write_is_recorded(ledger, editor, node_id, monkeypatch):
    monkeypatch.setattr(graph_actions.SetPropertyAction, "execute", _raising(RuntimeError("boom")))

    assert editor.set_property(node_id, "value_a", 2.5, record=False) is False

    (entry,) = ledger.query().entries
    assert entry.operation == "Apply edit"
    assert entry.graph_id == editor.graph.graph_id
    assert entry.node_id == node_id


def test_a_refused_unrecorded_value_write_is_unrecorded(ledger, editor, node_id, monkeypatch):
    monkeypatch.setattr(graph_actions.SetPropertyAction, "execute", _raising(Refusal("stale")))

    assert editor.set_property(node_id, "value_a", 2.5, record=False) is False

    assert ledger.query().total == 0


def test_a_failing_reset_is_recorded(ledger, editor, node_id, monkeypatch):
    def broken(*args, **kwargs):
        raise KeyError("capture")

    monkeypatch.setattr(graph_actions.RebuildNodesAction, "capture", broken)

    assert editor.reset_nodes([node_id]) is False

    (entry,) = ledger.query().entries
    assert entry.operation == "Reset nodes"
    assert entry.details["node_ids"] == [node_id]
