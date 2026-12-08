"""Stacking order: the ``z``/``stage_z`` fields, the order a view paints in, the four verbs."""

from __future__ import annotations

import pytest

from haywire.core.graph.editor import Editor
from haywire.core.graph.stacking import Restack, stacking_order
from haywire.core.graph.types import ValidationResult
from haywire.core.node.layout import PATCH, STAGE

pytestmark = pytest.mark.integration


def _key() -> str:
    from haybale_testing.nodes.testbed.print_probe import PrintProbeNode

    return PrintProbeNode.class_identity.registry_key


def _editor(graph, library_system) -> Editor:
    return Editor(graph, library_system.get_node_factory())


def _collect(graph) -> list[ValidationResult]:
    results: list[ValidationResult] = []
    graph._validation.subscribe(results.append)
    return results


def _node(graph, x: float = 0.0, y: float = 0.0):
    return graph.create_node_wrapper(_key(), position=(x, y))


def _four(graph):
    """Nodes ``a, b, c, d``, made in that order, all at z 0; returned with their ids."""
    wrappers = [_node(graph, 0, 100 * i) for i in range(4)]
    return wrappers, [w.node_id for w in wrappers]


def _zs(wrappers, channel=PATCH) -> list[int]:
    return [getattr(w.node.props, channel.z) for w in wrappers]


# ---------------------------------------------------------------------------
# Fields and order
# ---------------------------------------------------------------------------


def test_stacking_order_sorts_by_z_then_graph_order(graph_with_library_system):
    graph = graph_with_library_system
    (_, _, c, _), (a, b, c_id, d) = _four(graph)
    c.node.props.z = 5
    assert stacking_order(graph, PATCH) == [a, b, d, c_id]


# ---------------------------------------------------------------------------
# Verbs
# ---------------------------------------------------------------------------


def test_bring_to_front_writes_only_the_moving_nodes(graph_with_library_system, library_system):
    graph = graph_with_library_system
    editor = _editor(graph, library_system)
    (wa, wb, wc, wd), (a, b, c, d) = _four(graph)

    assert editor.restack_nodes([a, c], Restack.FRONT)
    assert stacking_order(graph, PATCH) == [b, d, a, c]
    assert (wa.node.props.z, wc.node.props.z) == (1, 2)
    assert not wb.node.props._is_locally_set("z")
    assert not wd.node.props._is_locally_set("z")


def test_front_past_the_limit_renumbers_as_ranks(graph_with_library_system, library_system):
    from haywire.core.graph.stacking import _Z_LIMIT

    graph = graph_with_library_system
    editor = _editor(graph, library_system)
    (wa, wb, wc, wd), (a, b, c, d) = _four(graph)
    wd.node.props.z = _Z_LIMIT

    assert editor.restack_nodes([a], Restack.FRONT)

    assert stacking_order(graph, PATCH) == [b, c, d, a]
    assert _zs([wb, wc, wd, wa]) == [0, 1, 2, 3]


def test_forward_steps_one_node(graph_with_library_system, library_system):
    graph = graph_with_library_system
    editor = _editor(graph, library_system)
    wrappers, (a, b, c, d) = _four(graph)

    assert editor.restack_nodes([a], Restack.FORWARD)
    assert stacking_order(graph, PATCH) == [b, a, c, d]

    assert editor.history_manager.undo()
    assert _zs(wrappers) == [0, 0, 0, 0]
    assert editor.restack_nodes([a, b], Restack.FORWARD)
    assert stacking_order(graph, PATCH) == [c, a, b, d]


def test_a_restack_is_one_undo_step_and_marks_unsaved(graph_with_library_system, library_system):
    graph = graph_with_library_system
    editor = _editor(graph, library_system)
    wrappers, (a, b, c, d) = _four(graph)
    results = _collect(graph)

    assert editor.restack_nodes([a], Restack.FRONT)
    assert any(r.requires_save() for r in results)

    assert editor.history_manager.undo()
    assert stacking_order(graph, PATCH) == [a, b, c, d]
    assert _zs(wrappers) == [0, 0, 0, 0]

    assert editor.history_manager.redo()
    assert stacking_order(graph, PATCH) == [b, c, d, a]


# ---------------------------------------------------------------------------
# New nodes land on top
# ---------------------------------------------------------------------------


def test_a_created_node_lands_on_top(graph_with_library_system, library_system):
    graph = graph_with_library_system
    editor = _editor(graph, library_system)
    _, (a, _, _, _) = _four(graph)

    fresh = editor.create_wrapper(_key(), (0.0, 0.0))
    assert fresh is not None
    assert fresh.node.props.z == 1
    assert stacking_order(graph, PATCH)[-1] == fresh.node_id

    assert editor.restack_nodes([a], Restack.FRONT)
    assert graph.node_wrappers[a].node.props.z == 2
    newer = editor.create_wrapper(_key(), (0.0, 0.0))
    assert newer is not None
    assert newer.node.props.z == 3
    assert stacking_order(graph, PATCH)[-1] == newer.node_id


def test_paste_lands_on_top_keeping_relative_order(graph_with_library_system, library_system):
    from haywire.core.graph.clipboard import build_clipboard_payload

    graph = graph_with_library_system
    editor = _editor(graph, library_system)
    wrappers, ids = _four(graph)
    for w in wrappers:
        w.node.props.on_stage = True
    p, q = wrappers[0], wrappers[1]
    p.node.props.stage_z, q.node.props.stage_z = 2, 1
    p.node.props.z, q.node.props.z = 2, 1

    payload = build_clipboard_payload(graph, [p.node_id, q.node_id], [], "s")
    pasted = editor.paste_clipboard(payload, *STAGE.to_canvas(300.0, 300.0), channel=STAGE)
    assert pasted is not None
    new_ids, _ = pasted
    assert len(new_ids) == 2

    for channel in (PATCH, STAGE):
        order = stacking_order(graph, channel)
        assert set(order[-2:]) == set(new_ids), channel.name
        # The copy of p (above q in the source) stays above the copy of q.
        top = graph.node_wrappers[order[-1]].node.props
        below = graph.node_wrappers[order[-2]].node.props
        assert getattr(top, channel.z) > getattr(below, channel.z)
    copy_of_p = new_ids[0]
    assert stacking_order(graph, STAGE)[-1] == copy_of_p


def test_expanding_a_group_keeps_its_contents_stacking_order(graph_with_library_system, library_system):
    graph = graph_with_library_system
    editor = _editor(graph, library_system)
    wrappers, (a, b, c, d) = _four(graph)
    for w in wrappers:
        w.node.props.on_stage = True
    assert editor.restack_nodes([a], Restack.FRONT)  # order b, c, d, a
    assert editor.restack_nodes([b], Restack.FRONT, STAGE)  # stage order a, c, d, b

    card_id, _ = editor.collapse_to_group(
        [a, b],
        "haywire-core:node:GraphNode",
        "haywire-core:node:SubgraphInputNode",
        "haywire-core:node:SubgraphOutputNode",
    )
    assert card_id is not None
    assert editor.expand_group(card_id)

    patch_order = [n for n in stacking_order(graph, PATCH) if n in (a, b)]
    stage_order = [n for n in stacking_order(graph, STAGE) if n in (a, b)]
    assert patch_order == [b, a]
    assert stage_order == [a, b]
    # Lifted out on top of what stayed in the host.
    assert set(stacking_order(graph, PATCH)[-2:]) == {a, b}
