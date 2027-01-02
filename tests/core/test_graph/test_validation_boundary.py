"""A node or edge failing inside a validation batch reaches the error ledger; the batch goes on.

The batch's guard is the last one: ``NodeWrapper.build`` and ``EdgeWrapper.build`` record
their own failures on the element's state and raise nothing. So the fault is planted, a
``build`` that raises, and the test checks what the guard's docstring
(``ValidationManager._run_batch_locked``) promises: the failure is reported and the other
elements of the same batch are still validated. The graph holds its clock, so both marks
land in one batch.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from haywire.core.errors.ledger import ErrorLedger, get_error_ledger, set_error_ledger
from haywire.core.graph.base import BaseGraph
from haywire.core.graph.types import ValidationResult
from tests.conftest import make_edge, make_node
from tests.core.test_graph.graph_setup import HeldScheduler

pytestmark = pytest.mark.integration

_ADD = "haybale-testing:node:AddFloatProbeNode"


@pytest.fixture
def ledger() -> Iterator[ErrorLedger]:
    previous = get_error_ledger()
    fresh = ErrorLedger(max_entries=5)
    set_error_ledger(fresh)
    yield fresh
    set_error_ledger(previous)


@pytest.fixture
def graph(own_ambient_di) -> Iterator[BaseGraph]:
    graph = BaseGraph(filestem="Boundary", validation_scheduler=HeldScheduler())
    yield graph
    graph.cleanup()


def _raises(*args: object, **kwargs: object) -> None:
    raise RuntimeError("build broke")


def _batches(graph: BaseGraph) -> list[ValidationResult]:
    seen: list[ValidationResult] = []
    graph.subscribe_to_validation(seen.append)
    return seen


def test_a_node_failing_validation_is_recorded_and_the_batch_goes_on(
    ledger: ErrorLedger, graph: BaseGraph, monkeypatch: pytest.MonkeyPatch
):
    bad, good = make_node(graph, _ADD), make_node(graph, _ADD)
    graph.force_validation()
    ledger.clear()
    monkeypatch.setattr(bad, "build", _raises)
    seen = _batches(graph)

    graph.request_node_rebuild(bad.node_id)
    graph.request_node_rebuild(good.node_id)
    graph.force_validation()

    (result,) = seen
    assert set(result.nodes) == {good.node_id}
    (entry,) = ledger.query().entries
    assert entry.operation == "Validate node"
    assert entry.node_id == bad.node_id
    assert entry.graph_id == graph.graph_id
    assert entry.registry_key == _ADD
    assert entry.details["reason"] == "NODE_RESET_REQUESTED"


def test_an_edge_failing_validation_is_recorded_and_the_batch_goes_on(
    ledger: ErrorLedger, graph: BaseGraph, monkeypatch: pytest.MonkeyPatch
):
    a = make_node(graph, _ADD, position=(0, 0))
    b = make_node(graph, _ADD, position=(300, 0))
    bad = make_edge(graph, a.node_id, "result", b.node_id, "value_a")
    good = make_edge(graph, a.node_id, "result", b.node_id, "value_b")
    graph.force_validation()
    ledger.clear()
    monkeypatch.setattr(bad, "build", _raises)
    seen = _batches(graph)

    graph.request_edge_revalidation(bad.edge_id)
    graph.request_edge_revalidation(good.edge_id)
    graph.force_validation()

    (result,) = seen
    assert set(result.edges) == {good.edge_id}
    (entry,) = ledger.query().entries
    assert entry.operation == "Validate edge"
    assert entry.edge_id == bad.edge_id
    assert entry.graph_id == graph.graph_id
    assert entry.details["reason"] == "EDGE_VALIDATION_REQUESTED"
