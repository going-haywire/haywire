"""The clipboard payload a copy builds, and the test a paste makes of one.

The expected values come from the docstrings of ``build_clipboard_payload`` and
``is_haywire_payload`` (``haywire.core.graph.clipboard``): only edges with both ends
copied, unknown ids skipped, boundary nodes left out, a bounding box over the copied
positions, and a payload accepted only at this version with a numeric timestamp.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import pytest

from haywire.core.graph.base import BaseGraph
from haywire.core.graph.clipboard import (
    CLIPBOARD_FORMAT_VERSION,
    build_clipboard_payload,
    is_haywire_payload,
)
from haywire.core.graph.editor import Editor
from haywire.core.graph.scheduler import SyncScheduler
from haywire.core.graph.subgraph import SubgraphDefinition
from haywire.core.node.node_wrapper import NodeWrapper
from tests.conftest import make_edge, make_node
from tests.core.test_graph.graph_setup import session_ambient

pytestmark = pytest.mark.integration

_ADD = "haybale-testing:node:AddFloatProbeNode"
_OUTPUT = "haywire-core:node:SubgraphOutputNode"


@dataclass
class _Copied:
    """A graph to copy from: ``a`` -> ``b`` -> ``c``, and a Subgraph whose adder feeds its Output."""

    graph: BaseGraph
    a: NodeWrapper
    b: NodeWrapper
    c: NodeWrapper
    a_to_b: str
    b_to_c: str
    definition: SubgraphDefinition
    output: NodeWrapper
    inner: NodeWrapper
    inner_to_output: str


def _slot(node: Any) -> str:
    """The id of the Output node's open slot, which grows the interface when an edge lands on it."""
    from haywire.barn.builtin.types import ADD

    return next(p.id for p in node.get_all_ports() if p.type_cls is not None and issubclass(p.type_cls, ADD))


@pytest.fixture(scope="module")
def copied(library_system) -> Iterator[_Copied]:
    """Built once: building a payload only reads the graph."""
    with session_ambient(library_system):
        graph = BaseGraph(filestem="Copied", validation_scheduler=SyncScheduler())
        a = make_node(graph, _ADD, position=(100, 200))
        b = make_node(graph, _ADD, position=(300, 0))
        c = make_node(graph, _ADD, position=(500, 600))
        a_to_b = make_edge(graph, a.node_id, "result", b.node_id, "value_a").edge_id
        b_to_c = make_edge(graph, b.node_id, "result", c.node_id, "value_a").edge_id

        definition = graph.add_subgraph(SubgraphDefinition(key="sg", label="Group"))
        output = make_node(definition, _OUTPUT)
        inner = make_node(definition, _ADD)
        inner_to_output = make_edge(definition, inner.node_id, "result", output.node_id, _slot(output.node))
        graph.force_validation()
    yield _Copied(graph, a, b, c, a_to_b, b_to_c, definition, output, inner, inner_to_output.edge_id)
    graph.cleanup()


def test_a_pasted_node_keeps_the_value_set_on_it(graph_with_library_system, library_system):
    """The copy carries the node's data, so the paste is the node as it was, not as its class makes it."""
    graph = graph_with_library_system
    editor = Editor(graph, library_system.get_node_factory())
    original = make_node(graph, _ADD)
    original.node.ports["value_a"].data.set_value(4.5)

    pasted = editor.paste_clipboard(build_clipboard_payload(graph, [original.node_id], []), 400.0, 400.0)

    assert pasted is not None
    (copy_id,) = pasted[0]
    copy = graph.get_node_wrapper(copy_id)
    assert copy is not None
    assert copy is not original
    assert copy.node.ports["value_a"].data.get_own_value() == 4.5


def test_a_payload_is_one_this_version_can_paste(copied: _Copied):
    payload = build_clipboard_payload(copied.graph, [copied.a.node_id], [])

    assert is_haywire_payload(payload)


def test_only_an_edge_with_both_ends_copied_goes_with_the_nodes(copied: _Copied):
    """``b`` -> ``c`` leaves the copy, since ``c`` stays behind: a paste is always self-consistent."""
    payload = build_clipboard_payload(
        copied.graph, [copied.a.node_id, copied.b.node_id], [copied.a_to_b, copied.b_to_c]
    )

    assert set(payload["nodes"]) == {copied.a.node_id, copied.b.node_id}
    assert set(payload["edges"]) == {copied.a_to_b}


def test_an_id_the_graph_does_not_know_is_skipped(copied: _Copied):
    payload = build_clipboard_payload(copied.graph, [copied.a.node_id, "gone"], ["gone_too"])

    assert set(payload["nodes"]) == {copied.a.node_id}
    assert payload["edges"] == {}


def test_the_bounding_box_spans_the_copied_nodes(copied: _Copied):
    """``b`` sits at y 0, the default its saved data leaves out: the box still reaches it."""
    payload = build_clipboard_payload(copied.graph, [copied.a.node_id, copied.b.node_id], [])

    assert payload["bounding_box"] == {"min_x": 100.0, "min_y": 0.0, "max_x": 300.0, "max_y": 200.0}


def test_an_empty_selection_has_an_empty_box(copied: _Copied):
    payload = build_clipboard_payload(copied.graph, [], [])

    assert payload["nodes"] == {}
    assert payload["bounding_box"] == {"min_x": 0.0, "min_y": 0.0, "max_x": 0.0, "max_y": 0.0}


def test_a_boundary_node_is_left_out(copied: _Copied):
    """A Subgraph Output pasted into an ordinary graph would stand for nothing."""
    payload = build_clipboard_payload(
        copied.definition, [copied.output.node_id, copied.inner.node_id], [copied.inner_to_output]
    )

    assert set(payload["nodes"]) == {copied.inner.node_id}


def test_an_edge_onto_a_left_out_boundary_node_goes_with_it(copied: _Copied):
    """Both ends were selected, but only one was copied."""
    payload = build_clipboard_payload(
        copied.definition, [copied.output.node_id, copied.inner.node_id], [copied.inner_to_output]
    )

    assert payload["edges"] == {}


def _refused(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "not a dict": "plain text",
        "no marker": {key: value for key, value in payload.items() if key != "haywire_clipboard"},
        "another version": {**payload, "format_version": CLIPBOARD_FORMAT_VERSION + 1},
        "no source": {key: value for key, value in payload.items() if key != "source"},
        "no timestamp": {**payload, "source": {}},
        "a timestamp that is no number": {**payload, "source": {"timestamp": "yesterday"}},
    }


@pytest.mark.parametrize(
    "case",
    [
        "not a dict",
        "no marker",
        "another version",
        "no source",
        "no timestamp",
        "a timestamp that is no number",
    ],
)
def test_anything_but_a_payload_of_this_version_is_refused(copied: _Copied, case: str):
    """Each case is a real payload with one requirement of ``is_haywire_payload`` broken."""
    payload = build_clipboard_payload(copied.graph, [copied.a.node_id], [])

    assert is_haywire_payload(_refused(payload)[case]) is False
