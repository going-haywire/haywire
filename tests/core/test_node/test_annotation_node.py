"""The annotation node: a box of text whose card sides each grow a set of swinglets for styled arrows."""

from __future__ import annotations

from typing import Any

import pytest

from haywire.core.graph.base import BaseGraph
from haywire.core.graph.scheduler import SyncScheduler
from haywire.core.types import PortOrigin
from tests.conftest import make_edge, make_node

pytestmark = pytest.mark.integration


@pytest.fixture
def graph(library_system) -> BaseGraph:
    return BaseGraph(filestem="Annotation Graph", validation_scheduler=SyncScheduler())


def _key() -> str:
    from haywire.barn.builtin.nodes.annotation import AnnotationNode

    return AnnotationNode.class_identity.registry_key


def _notes(graph: BaseGraph):
    a = make_node(graph, _key(), position=(0, 0))
    b = make_node(graph, _key(), position=(400, 0))
    return a, b


def test_linking_two_notes_grows_a_pin_on_each_side_used(graph):
    from haywire.barn.builtin.types import ADD, ANNOTATION
    from haywire.barn.builtin.types.annotation import AnnotationStyle

    a, b = _notes(graph)
    edge = make_edge(graph, a.node_id, "bottom_0", b.node_id, "top_0")
    graph.force_validation()

    for wrapper, side in ((a, "bottom"), (b, "top")):
        grown = wrapper.node.ports[f"{side}_0"]
        assert grown.type_cls is ANNOTATION
        assert grown.origin is PortOrigin.RESOLVED
        assert grown.is_swinglet()
        assert wrapper.node.ports[f"{side}_1"].type_cls is ADD[ANNOTATION]
        assert wrapper.node.ports[f"{side}_1"].is_swinglet()

    assert edge.is_valid()
    assert isinstance(edge.style, AnnotationStyle)
    assert edge.propagation is None
    assert not edge.carries_values


def test_indices_are_never_reused(graph):
    from haywire.core.node.promotion import remove_port

    a, b = _notes(graph)
    make_edge(graph, a.node_id, "right_0", b.node_id, "left_0")
    graph.force_validation()
    assert remove_port(b.node, "left_0")
    graph.force_validation()

    make_edge(graph, a.node_id, "right_1", b.node_id, "left_1")
    graph.force_validation()
    assert "left_2" in b.node.ports
    assert "left_0" not in b.node.ports


def test_removing_a_grown_pin_leaves_its_edge_on_the_ghost(graph):
    from haywire.core.node.promotion import remove_port

    a, b = _notes(graph)
    edge = make_edge(graph, a.node_id, "bottom_0", b.node_id, "top_0")
    graph.force_validation()

    assert remove_port(b.node, "top_0")
    graph.force_validation()

    assert edge.edge_id in graph.edge_wrappers
    assert not edge.is_valid()
    assert "top_1" in b.node.ports


def _delete(graph, *edge_ids):
    from haywire.core.undo.actions.graph_actions import RemoveElementsAction

    action = RemoveElementsAction(graph, edges=list(edge_ids), release_pins=True)
    action.execute()
    graph.force_validation()
    return action


def test_deleting_the_last_arrow_removes_the_pin_on_both_notes(graph):
    from haywire.barn.builtin.types import ADD, ANNOTATION

    a, b = _notes(graph)
    edge = make_edge(graph, a.node_id, "right_0", b.node_id, "left_0")
    graph.force_validation()

    _delete(graph, edge.edge_id)

    for wrapper, side in ((a, "right"), (b, "left")):
        assert f"{side}_0" not in wrapper.node.ports
        assert wrapper.node.ports[f"{side}_1"].type_cls is ADD[ANNOTATION]


def test_undoing_a_new_arrow_removes_the_pins_it_grew_and_redo_restores_them(graph):
    from haywire.barn.builtin.types import ADD, ANNOTATION
    from haywire.core.undo.actions.graph_actions import AddEdgeAction

    a, b = _notes(graph)
    action = AddEdgeAction(graph, a.node_id, "right_0", b.node_id, "left_0")
    action.execute()
    graph.force_validation()
    assert a.node.ports["right_0"].type_cls is ANNOTATION

    action.undo()
    graph.force_validation()
    for wrapper, side in ((a, "right"), (b, "left")):
        assert f"{side}_0" not in wrapper.node.ports
        assert wrapper.node.ports[f"{side}_1"].type_cls is ADD[ANNOTATION]
    assert not graph.edge_wrappers

    action.execute()
    graph.force_validation()
    assert a.node.ports["right_0"].is_linked()
    assert b.node.ports["left_0"].is_linked()
    assert all(e.is_valid() for e in graph.edge_wrappers.values())


def test_a_note_round_trips_with_its_pins_text_and_edge_style(graph):
    from haywire.barn.builtin.types import ANNOTATION
    from haywire.barn.builtin.types.annotation import AnnotationStyle

    a, b = _notes(graph)
    props: Any = a.node.annotation
    props.text = "line 1\nline 2"
    edge = make_edge(graph, a.node_id, "right_0", b.node_id, "left_0")
    graph.force_validation()
    assert isinstance(edge.style, AnnotationStyle)
    edge.style.color = "#ff0000"

    data = graph.to_dict()
    loaded = BaseGraph(filestem="Loaded", validation_scheduler=SyncScheduler())
    assert loaded.load_from_dict(data)
    loaded.force_validation()

    la = loaded.node_wrappers[a.node_id]
    lb = loaded.node_wrappers[b.node_id]
    loaded_props: Any = la.node.annotation  # type: ignore[attr-defined]
    assert loaded_props.text == "line 1\nline 2"
    assert la.node.ports["right_0"].type_cls is ANNOTATION
    assert la.node.ports["right_0"].is_swinglet()
    assert "right_1" in la.node.ports
    assert lb.node.ports["left_0"].type_cls is ANNOTATION
    assert "left_2" not in lb.node.ports
    (reloaded,) = loaded.edge_wrappers.values()
    assert reloaded.is_valid()
    assert isinstance(reloaded.style, AnnotationStyle)
    assert reloaded.style.color == "#ff0000"
