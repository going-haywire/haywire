"""Unit tests for node_data-carrying creation and the paste action."""

from __future__ import annotations

from typing import Any, cast

import pytest

pytestmark = pytest.mark.unit


def test_add_node_action_redo_reuses_wrapper_without_recreating():
    """A second _execute_impl() (redo) must re-add the existing wrapper via
    add_node_wrapper, not recreate it through create_node_wrapper.
    """
    from haywire.core.undo.actions.graph_actions import AddNodeAction

    calls = {"create": 0, "add": 0}
    sentinel = object()

    class _G:
        node_wrappers: dict = {}

        def create_node_wrapper(self, registry_key, position, node_data=None, node_id=None, props=None):
            calls["create"] += 1
            return sentinel

        def add_node_wrapper(self, wrapper):
            calls["add"] += 1
            assert wrapper is sentinel  # redo re-adds the SAME built wrapper
            return wrapper

    action = AddNodeAction(
        graph=cast(Any, _G)(), registry_key="k", position=(0, 0), node_data={"a": 1}, on_top=False
    )
    action._execute_impl()  # first execution -> create
    action._execute_impl()  # redo -> add, NOT create
    assert calls["create"] == 1
    assert calls["add"] == 1
    assert action.wrapper is sentinel


def _payload(nodes, edges):
    return {
        "haywire_clipboard": True,
        "format_version": 1,
        "source": {"session_id": "s", "timestamp": 1.0},
        "bounding_box": {"min_x": 0.0, "min_y": 0.0, "max_x": 0.0, "max_y": 0.0},
        "nodes": nodes,
        "edges": edges,
    }


def test_paste_skips_an_id_already_minted_in_the_same_paste():
    """The graph only checks ids it already holds, and pasted siblings are not in
    the graph yet at mint time — so paste must dedup against its own mints or two
    pasted nodes can collide (reachable with the short 6-hex suffix).
    """
    from haywire.core.undo.actions.graph_actions import AddNodeAction, PasteClipboardAction

    payload = _payload(
        nodes={
            "n1": {
                "node_id": "n1",
                "registry_key": "k",
                "node_data": {"props": {"values": {"posX": 0.0, "posY": 0.0}}},
            },
            "n2": {
                "node_id": "n2",
                "registry_key": "k",
                "node_data": {"props": {"values": {"posX": 10.0, "posY": 0.0}}},
            },
        },
        edges={},
    )
    # The graph hands out the same id twice before yielding a fresh one.
    ids = iter(["dup", "dup", "fresh"])

    class _G:
        node_wrappers: dict = {}

        def generate_unique_node_id(self, registry_key="node"):
            return next(ids)

    action = PasteClipboardAction(graph=cast(Any, _G)(), payload=payload, paste_x=0.0, paste_y=0.0)
    node_actions = [a for a in action.actions if isinstance(a, AddNodeAction)]
    assert {a.node_id for a in node_actions} == {"dup", "fresh"}
    assert action.new_node_ids == ["dup", "fresh"]


def test_paste_execution_edge_connects_created_nodes():
    """EXECUTION-level test: run the composite against a recording fake graph
    whose create_edge_wrapper raises KeyError if an endpoint id was never
    registered by create_node_wrapper. The created node must adopt the
    pre-minted id so the edge connects.
    """
    from haywire.core.undo.actions.graph_actions import PasteClipboardAction

    payload = _payload(
        nodes={
            "n1": {
                "node_id": "n1",
                "registry_key": "k",
                "node_data": {"props": {"values": {"posX": 0.0, "posY": 0.0}}},
            },
            "n2": {
                "node_id": "n2",
                "registry_key": "k",
                "node_data": {"props": {"values": {"posX": 10.0, "posY": 0.0}}},
            },
        },
        edges={
            "e": {
                "source_node_id": "n1",
                "outlet_port_id": "o",
                "sink_node_id": "n2",
                "inlet_port_id": "i",
                "chain_adapter_keys": [],
                "propagation": "eager",
            },
        },
    )

    class _RecordingGraph:
        """Mimics the real graph: create_node_wrapper registers a node under the
        id it actually uses; create_edge_wrapper does node_wrappers[id] and
        raises KeyError on a miss (exactly the real bug).
        """

        def __init__(self):
            self.node_wrappers = {}
            self.edges = []
            self._counter = 0

        def generate_unique_node_id(self, registry_key="node"):
            self._counter += 1
            return f"minted_{self._counter}"

        def create_node_wrapper(self, registry_key, position, node_data=None, node_id=None, props=None):
            # The real base.py mints its OWN id when node_id is None.
            if node_id is None:
                node_id = self.generate_unique_node_id(registry_key)
            wrapper = type("W", (), {"node_id": node_id, "node": type("N", (), {"ports": {}})()})()
            self.node_wrappers[node_id] = wrapper
            return wrapper

        def get_node_wrapper(self, node_id):
            return self.node_wrappers.get(node_id)

        def create_edge_wrapper(
            self, source_node_id, outlet_port_id, sink_node_id, inlet_port_id, propagation=None, style=None
        ):
            # Real graph indexes node_wrappers by id -> KeyError if absent.
            _ = self.node_wrappers[source_node_id]
            _ = self.node_wrappers[sink_node_id]
            edge = type("E", (), {"source": source_node_id, "sink": sink_node_id, "edge_id": "edge_0"})()
            self.edges.append(edge)
            return edge

        def add_node_wrapper(self, wrapper):
            self.node_wrappers[wrapper.node_id] = wrapper
            return wrapper

        def remove_node_wrapper(self, wrapper):
            self.node_wrappers.pop(wrapper.node_id, None)
            return wrapper

        def add_edge_wrapper(self, wrapper):
            self.edges.append(wrapper)
            return wrapper

        def remove_edge_wrapper(self, edge_id):
            self.edges = [e for e in self.edges if getattr(e, "edge_id", None) != edge_id]
            return None

    graph = _RecordingGraph()
    action = PasteClipboardAction(graph=cast(Any, graph), payload=payload, paste_x=0.0, paste_y=0.0)

    # EXECUTE the composite (this is what unit tests never did).
    action._execute_impl()

    # Two new nodes created, ids differ from originals (n1/n2).
    assert len(graph.node_wrappers) == 2
    assert "n1" not in graph.node_wrappers
    assert "n2" not in graph.node_wrappers

    # Exactly one edge, connecting the two CREATED node ids (remap agreed).
    assert len(graph.edges) == 1
    edge = graph.edges[0]
    assert edge.source in graph.node_wrappers
    assert edge.sink in graph.node_wrappers
    assert edge.source != edge.sink

    # Undo removes everything (single composite).
    action._undo_impl()
    assert len(graph.node_wrappers) == 0
    assert len(graph.edges) == 0


@pytest.mark.integration
class TestPasteExecutionIntegration:
    """Execute a paste-with-edge against a REAL graph with real nodes/edges,
    end-to-end, and confirm the pasted edge connects the two newly-created
    nodes (no KeyError).
    """

    def _two_connected_nodes(self, graph):
        # AddFloatProbeNode has only FLOAT ports — serializes cleanly (the
        # CALLBACK port on EdgeLinkProbeNode trips an unrelated to_dict quirk).
        from haybale_testing.nodes.testbed.add_float_probe import AddFloatProbeNode

        key = AddFloatProbeNode.class_identity.registry_key
        node_a = graph.create_node_wrapper(key, position=(100, 100))
        node_b = graph.create_node_wrapper(key, position=(300, 100))
        edge = graph.create_edge_wrapper(node_a.node_id, "result", node_b.node_id, "value_a")
        assert edge.state.is_valid()
        return node_a, node_b, edge

    def test_paste_with_edge_connects_new_nodes(self, graph_with_library_system, library_system):
        from haywire.core.graph.clipboard import build_clipboard_payload
        from haywire.core.undo.actions.graph_actions import PasteClipboardAction

        graph = graph_with_library_system
        node_a, node_b, edge = self._two_connected_nodes(graph)
        original_ids = {node_a.node_id, node_b.node_id}

        payload = build_clipboard_payload(
            graph,
            node_ids=[node_a.node_id, node_b.node_id],
            edge_ids=[edge.edge_id],
            session_id="test-session",
        )
        assert len(payload["nodes"]) == 2
        assert len(payload["edges"]) == 1  # both-endpoints edge retained

        action = PasteClipboardAction(graph=cast(Any, graph), payload=payload, paste_x=500.0, paste_y=500.0)
        # EXECUTE the paste against the real graph.
        action._execute_impl()

        # Two NEW nodes exist with ids distinct from the originals.
        all_node_ids = set(graph.node_wrappers.keys())
        new_node_ids = all_node_ids - original_ids
        assert len(new_node_ids) == 2

        # An edge connects the two NEW nodes — remap + creation agreed.
        pasted_edges = [
            e
            for e in graph.edge_wrappers.values()
            if e.edge.source_node_id in new_node_ids and e.edge.sink_node_id in new_node_ids
        ]
        assert len(pasted_edges) == 1
        assert pasted_edges[0].state.is_valid()

        # Undo removes the pasted nodes + edge (single composite), leaving
        # only the originals.
        action._undo_impl()
        assert set(graph.node_wrappers.keys()) == original_ids

    def test_paste_node_lands_at_offset_position_not_original(
        self, graph_with_library_system, library_system
    ):
        """The pasted node's FINAL position (after build()'s
        _initialize_from_dict restores props.posX/posY) must be the paste
        point, NOT the original position.

        AddNodeAction(position=) is applied early via set_position, but
        _initialize_from_dict() then restores the serialized posX/posY. Unless
        PasteClipboardAction overwrites those props, the pasted node lands on
        top of its source. Single-node selection => bbox.min == the node's own
        pos => offset lands the node AT the paste point.
        """
        from haybale_testing.nodes.testbed.add_float_probe import AddFloatProbeNode
        from haywire.core.graph.clipboard import build_clipboard_payload
        from haywire.core.undo.actions.graph_actions import PasteClipboardAction

        graph = graph_with_library_system
        key = AddFloatProbeNode.class_identity.registry_key

        # Real node at a KNOWN position.
        orig_x, orig_y = 500.0, 600.0
        node = graph.create_node_wrapper(key, position=(orig_x, orig_y))
        node.node.props.set_position((orig_x, orig_y))
        assert node.node.props.posX == orig_x
        assert node.node.props.posY == orig_y
        original_ids = set(graph.node_wrappers.keys())

        payload = build_clipboard_payload(
            graph,
            node_ids=[node.node_id],
            edge_ids=[],
            session_id="test-session",
        )
        assert len(payload["nodes"]) == 1

        # Paste at a DIFFERENT point; single-node bbox.min == node pos, so the
        # offset lands the node exactly at the paste point.
        paste_x, paste_y = 1234.0, 4321.0
        action = PasteClipboardAction(
            graph=cast(Any, graph), payload=payload, paste_x=paste_x, paste_y=paste_y
        )
        action._execute_impl()

        new_node_ids = set(graph.node_wrappers.keys()) - original_ids
        assert len(new_node_ids) == 1
        pasted = graph.node_wrappers[next(iter(new_node_ids))]

        # FINAL position (post build()/from_dict restore) is the paste point...
        assert pasted.node.props.posX == paste_x
        assert pasted.node.props.posY == paste_y
        # ...and NOT the original.
        assert (pasted.node.props.posX, pasted.node.props.posY) != (orig_x, orig_y)

        action._undo_impl()
        assert set(graph.node_wrappers.keys()) == original_ids


def test_paste_of_a_node_at_the_origin_lands_at_the_paste_point():
    from haywire.core.node.layout import position_of
    from haywire.core.undo.actions.graph_actions import AddNodeAction, PasteClipboardAction

    # Props serialize sparsely: the node at (0, 0) carries no posX/posY at all.
    payload = _payload(
        nodes={
            "n1": {"node_id": "n1", "registry_key": "k", "node_data": {}},
            "n2": {
                "node_id": "n2",
                "registry_key": "k",
                "node_data": {"props": {"values": {"posX": 300.0, "posY": 200.0}}},
            },
        },
        edges={},
    )
    payload["bounding_box"] = {"min_x": 0.0, "min_y": 0.0, "max_x": 300.0, "max_y": 200.0}
    ids = iter(["new_a", "new_b"])

    class _G:
        node_wrappers: dict = {}

        def generate_unique_node_id(self, registry_key="node"):
            return next(ids)

    action = PasteClipboardAction(graph=cast(Any, _G)(), payload=payload, paste_x=1000.0, paste_y=1000.0)
    landed = {
        a.node_id: position_of({"node_data": a.node_data})
        for a in action.actions
        if isinstance(a, AddNodeAction)
    }
    assert landed == {"new_a": (1000.0, 1000.0), "new_b": (1300.0, 1200.0)}
