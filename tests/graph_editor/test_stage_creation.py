"""A node made on a stage canvas lands on stage, and near its siblings in the patch.

Two seams. Where a node lands is the level ``Editor``'s: ``create_wrapper``, ``paste_clipboard``
and ``split_edge_with_reroute`` take the layout channel of the canvas the user acted on and, on
the stage, where the patch canvas looks; the placement rules are checked there, on a real graph.
What the canvas hands the editor is the graph editor's: a real editor
(``tests/graph_editor/real_editor.py``) shows its stage view, the browser sends the create, the
paste, the edge menu's right-click, and the shell sends Duplicate; a test reads the graph, the
session's selection and the undo history.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import pytest

from haybale_graph_editor.editors.graph_canvas.handlers.selection import DUPLICATE_OFFSET
from haybale_graph_editor.states.edit_state import EditState
from haywire.core.graph.base import BaseGraph
from haywire.core.graph.clipboard import build_clipboard_payload
from haywire.core.graph.editor import Editor
from haywire.core.graph.stage import next_stage_spot, stage_position_for_patch
from haywire.core.node.inspector import NodeInstanceInspector
from haywire.core.node.layout import PATCH, STAGE
from haywire.core.signals import Duplicate
from haywire.ui.components.graph.event_definitions import (
    NodeCreateRequestEvent,
    SelectionChangedEvent,
    SplitEdgeWithRerouteEvent,
    UserPasteClipboardEvent,
)
from tests.conftest import make_node
from tests.graph_editor.real_editor import OpenGraph, Studio, browser_sends, canvas_of, open_graph_editor
from tests.graph_editor.test_graph_editor_views import _browser_reports_viewport, _show, _view_on_screen
from tests.ui.user_wait import eventually

_ADD = "haybale-testing:node:AddFloatProbeNode"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def editor(graph_with_library_system: BaseGraph, library_system) -> Editor:
    return Editor(graph_with_library_system, library_system.get_node_factory())


def _props(graph: BaseGraph, node_id: str):
    wrapper = graph.get_node_wrapper(node_id)
    assert wrapper is not None
    return wrapper.node.props


def _assert_on_stage(
    graph: BaseGraph, node_id: str, x: float, y: float, patch: tuple[float, float] | None = None
) -> None:
    props = _props(graph, node_id)
    assert props.on_stage is True
    assert props.get_position(STAGE) == (x, y)
    assert props.get_position(PATCH) == (patch or (x, y))
    assert props.stage_size_adapt == "auto"


def _assert_patch(graph: BaseGraph, node_id: str, x: float, y: float) -> None:
    props = _props(graph, node_id)
    assert props.on_stage is False
    assert props.get_position(PATCH) == (x, y)


def _new_ids(graph: BaseGraph, before: set[str]) -> list[str]:
    return sorted(set(graph.node_wrappers) - before)


def _by_patch_x(graph: BaseGraph, ids: list[str]) -> list[str]:
    return sorted(ids, key=lambda i: _props(graph, i).posX)


def _stage_node(editor: Editor, stage: tuple[float, float], patch: tuple[float, float]):
    wrapper = make_node(editor.graph, _ADD, position=patch)
    wrapper.node.props.on_stage = True
    wrapper.node.props.stage_x, wrapper.node.props.stage_y = stage
    return wrapper


def _payload(graph: BaseGraph, ids: list[str]) -> dict[str, Any]:
    return build_clipboard_payload(graph, ids, [], "s")


# ---------------------------------------------------------------------------
# Where the Editor places a node made on the stage
# ---------------------------------------------------------------------------


def test_create_on_stage_lands_in_the_patch_at_the_same_offset_from_its_siblings(editor):
    _stage_node(editor, (0.0, 0.0), (1000.0, 800.0))
    _stage_node(editor, (100.0, 40.0), (1200.0, 880.0))
    before = set(editor.graph.node_wrappers)

    # Stage centroid (50, 20), patch centroid (1100, 840); new node at stage (150, 120).
    assert editor.create_wrapper(_ADD, (350.0, 320.0), STAGE) is not None

    (node_id,) = _new_ids(editor.graph, before)
    _assert_on_stage(editor.graph, node_id, 150.0, 120.0, patch=(1200.0, 940.0))
    assert editor.undo()
    assert set(editor.graph.node_wrappers) == before


def test_siblings_win_over_the_patch_viewport_centre(editor):
    _stage_node(editor, (0.0, 0.0), (1000.0, 800.0))
    before = set(editor.graph.node_wrappers)

    assert editor.create_wrapper(_ADD, (250.0, 230.0), STAGE, patch_fallback=(2000.0, 1500.0)) is not None

    (node_id,) = _new_ids(editor.graph, before)
    _assert_on_stage(editor.graph, node_id, 50.0, 30.0, patch=(1050.0, 830.0))


def test_create_on_an_empty_stage_without_a_patch_viewport_uses_the_all_nodes_centroid(editor):
    make_node(editor.graph, _ADD, position=(100, 100))
    make_node(editor.graph, _ADD, position=(300, 200))
    before = set(editor.graph.node_wrappers)

    assert editor.create_wrapper(_ADD, (500.0, 340.0), STAGE) is not None

    (node_id,) = _new_ids(editor.graph, before)
    _assert_on_stage(editor.graph, node_id, 300.0, 140.0, patch=(200.0, 150.0))


def test_create_in_the_patch_ignores_a_patch_fallback_and_the_stage(editor):
    _stage_node(editor, (0.0, 0.0), (1000.0, 800.0))
    before = set(editor.graph.node_wrappers)

    assert editor.create_wrapper(_ADD, (500.0, 340.0), PATCH, patch_fallback=(2000.0, 1500.0)) is not None

    (node_id,) = _new_ids(editor.graph, before)
    _assert_patch(editor.graph, node_id, 500.0, 340.0)


def test_create_on_stage_left_of_the_origin_clamps_to_the_origin(editor):
    assert editor.create_wrapper(_ADD, (100.0, 340.0), STAGE) is not None

    (node_id,) = _new_ids(editor.graph, set())
    _assert_on_stage(editor.graph, node_id, 0.0, 140.0)
    assert editor.undo()
    assert not editor.graph.node_wrappers


# ---------------------------------------------------------------------------
# Where the Editor places a paste
# ---------------------------------------------------------------------------


def test_paste_on_stage_overrides_copied_stage_props(editor):
    a = _stage_node(editor, (50.0, 70.0), (100.0, 100.0))
    before = set(editor.graph.node_wrappers)

    assert editor.paste_clipboard(_payload(editor.graph, [a.node_id]), 400.0, 300.0, STAGE) is not None

    (new_id,) = _new_ids(editor.graph, before)
    # The one node on stage is the sibling: patch (100, 100) + (stage (200, 100) - stage (50, 70)).
    _assert_on_stage(editor.graph, new_id, 200.0, 100.0, patch=(250.0, 130.0))


def _paste(editor: Editor, ids: list[str], x: float, y: float, channel=PATCH) -> list[str]:
    """Paste a copy of ``ids`` at canvas ``(x, y)``; return the new ids."""
    before = set(editor.graph.node_wrappers)
    assert editor.paste_clipboard(_payload(editor.graph, ids), x, y, channel) is not None
    return _new_ids(editor.graph, before)


def test_patch_paste_of_an_on_stage_copy_lands_on_stage_by_the_mirrored_centroid_rule(editor):
    a = _stage_node(editor, (0.0, 0.0), (1000.0, 800.0))
    b = _stage_node(editor, (100.0, 40.0), (1200.0, 880.0))
    before = set(editor.graph.node_wrappers)

    # Stage centroid (50, 20), patch centroid (1100, 840): paste point (1150, 900) -> stage (100, 80).
    (new_id,) = _paste(editor, [a.node_id], 1150.0, 900.0)

    _assert_on_stage(editor.graph, new_id, 100.0, 80.0, patch=(1150.0, 900.0))
    assert editor.undo()
    assert set(editor.graph.node_wrappers) == before
    assert b.node.props.on_stage


def test_patch_paste_of_several_on_stage_copies_keeps_their_relative_stage_layout(editor):
    a = _stage_node(editor, (0.0, 0.0), (1000.0, 800.0))
    b = _stage_node(editor, (100.0, 40.0), (1200.0, 880.0))

    new_a, new_b = _by_patch_x(editor.graph, _paste(editor, [a.node_id, b.node_id], 1150.0, 900.0))

    _assert_on_stage(editor.graph, new_a, 100.0, 80.0, patch=(1150.0, 900.0))
    _assert_on_stage(editor.graph, new_b, 200.0, 120.0, patch=(1350.0, 980.0))


def test_patch_paste_of_an_off_stage_copy_stays_off_stage(editor):
    _stage_node(editor, (0.0, 0.0), (1000.0, 800.0))
    off = make_node(editor.graph, _ADD, position=(100, 100))

    (new_id,) = _paste(editor, [off.node_id], 400.0, 300.0)

    _assert_patch(editor.graph, new_id, 400.0, 300.0)


def test_patch_paste_mixing_on_and_off_stage_copies_places_only_the_on_stage_ones(editor):
    a = _stage_node(editor, (0.0, 0.0), (1000.0, 800.0))
    off = make_node(editor.graph, _ADD, position=(1100, 800))

    new_on, new_off = _by_patch_x(editor.graph, _paste(editor, [a.node_id, off.node_id], 1000.0, 800.0))

    _assert_on_stage(editor.graph, new_on, 0.0, 0.0, patch=(1000.0, 800.0))
    _assert_patch(editor.graph, new_off, 1100.0, 800.0)


def test_patch_paste_anchors_the_stage_copies_on_their_own_patch_corner_not_the_selections(editor):
    a = _stage_node(editor, (0.0, 0.0), (1000.0, 800.0))
    _stage_node(editor, (100.0, 40.0), (1200.0, 880.0))
    off = make_node(editor.graph, _ADD, position=(900, 700))  # holds the selection's top-left

    # The on-stage copy lands at patch (1300, 1100): stage centroid (50, 20), patch centroid (1100, 840).
    new_off, new_on = _by_patch_x(editor.graph, _paste(editor, [a.node_id, off.node_id], 1200.0, 1000.0))

    _assert_patch(editor.graph, new_off, 1200.0, 1000.0)
    _assert_on_stage(editor.graph, new_on, 250.0, 280.0, patch=(1300.0, 1100.0))


def test_patch_paste_clamps_the_stage_copies_at_the_stage_origin_keeping_their_layout(editor):
    a = _stage_node(editor, (0.0, 0.0), (1000.0, 800.0))
    b = _stage_node(editor, (100.0, 40.0), (1200.0, 880.0))

    # The mapped corner is stage (-50, 180): x clamps to 0, y stays.
    new_a, new_b = _by_patch_x(editor.graph, _paste(editor, [a.node_id, b.node_id], 1000.0, 1000.0))

    _assert_on_stage(editor.graph, new_a, 0.0, 180.0, patch=(1000.0, 1000.0))
    _assert_on_stage(editor.graph, new_b, 100.0, 220.0, patch=(1200.0, 1080.0))


def test_patch_paste_clamps_both_axes_at_the_stage_origin(editor):
    a = _stage_node(editor, (0.0, 0.0), (1000.0, 800.0))
    _stage_node(editor, (100.0, 40.0), (1200.0, 880.0))

    # The mapped corner is stage (-250, -120).
    (new_id,) = _paste(editor, [a.node_id], 800.0, 700.0)

    _assert_on_stage(editor.graph, new_id, 0.0, 0.0, patch=(800.0, 700.0))


def test_stage_paste_clamps_the_patch_copies_at_the_patch_origin_keeping_their_layout(editor):
    a = make_node(editor.graph, _ADD, position=(100, 100))
    b = make_node(editor.graph, _ADD, position=(160, 130))
    _stage_node(editor, (60.0, 40.0), (10.0, 100.0))

    # Pasted at stage (0, 0): the sibling offset maps the patch corner to (-50, 60), x clamps to 0.
    new_a, new_b = _by_patch_x(editor.graph, _paste(editor, [a.node_id, b.node_id], 200.0, 200.0, STAGE))

    _assert_on_stage(editor.graph, new_a, 0.0, 0.0, patch=(0.0, 60.0))
    _assert_on_stage(editor.graph, new_b, 60.0, 30.0, patch=(60.0, 90.0))


def test_stage_paste_left_of_the_stage_origin_lands_at_the_origin(editor):
    a = make_node(editor.graph, _ADD, position=(100, 100))

    (new_id,) = _paste(editor, [a.node_id], 100.0, 340.0, STAGE)

    assert _props(editor.graph, new_id).get_position(STAGE) == (0.0, 140.0)


def test_patch_paste_on_an_empty_stage_uses_next_stage_spot(editor):
    a = _stage_node(editor, (70.0, 90.0), (100.0, 100.0))
    payload = _payload(editor.graph, [a.node_id])
    a.node.props.on_stage = False  # the stage is empty when the paste lands
    before = set(editor.graph.node_wrappers)

    assert editor.paste_clipboard(payload, 400.0, 300.0, PATCH) is not None

    (new_id,) = _new_ids(editor.graph, before)
    assert next_stage_spot(editor.graph, 1)[0] != (40.0, 40.0)  # the copy now occupies the stage
    _assert_on_stage(editor.graph, new_id, 40.0, 40.0, patch=(400.0, 300.0))


# ---------------------------------------------------------------------------
# Nodes made on the stage are whole nodes
# ---------------------------------------------------------------------------

_ANNOTATION = "haywire-core:node:AnnotationNode"
_SLIDER = "haybale-core:node:FloatSliderNode"


@pytest.mark.parametrize("registry_key", [_ADD, _ANNOTATION, _SLIDER])
def test_a_node_made_on_the_stage_canvas_has_the_ports_its_init_declares(editor, registry_key):
    # A stage-made node used to skip init(): its placement rode in as saved node data.
    patch_made = editor.create_wrapper(registry_key, position=(0.0, 0.0))
    stage_made = editor.create_wrapper(registry_key, position=(300.0, 300.0), channel=STAGE)
    assert patch_made is not None
    assert stage_made is not None
    assert type(stage_made.node).__name__ != "ErrorNode"
    assert sorted(stage_made.node.ports) == sorted(patch_made.node.ports)
    assert stage_made.node.ports, "every one of these declares ports"


def test_a_stage_made_node_keeps_its_ports_through_undo_redo_and_a_reload(editor):
    wrapper = editor.create_wrapper(_ANNOTATION, position=(300.0, 300.0), channel=STAGE)
    assert wrapper is not None
    ports = sorted(wrapper.node.ports)
    assert "left_0" in ports
    assert editor.undo()
    assert editor.redo()
    assert sorted(editor.graph.node_wrappers[wrapper.node_id].node.ports) == ports

    data = editor.graph.to_dict()
    editor.graph.clear()
    editor.graph.load_from_dict(data)
    assert sorted(editor.graph.node_wrappers[wrapper.node_id].node.ports) == ports


def test_create_node_wrapper_applies_props_after_init(graph_with_library_system):
    wrapper = graph_with_library_system.create_node_wrapper(
        _ANNOTATION, props={"on_stage": True, "stage_x": 40.0, "posX": 7.0}
    )
    assert wrapper is not None
    assert "left_0" in wrapper.node.ports
    assert wrapper.node.props.on_stage is True
    assert wrapper.node.props.stage_x == 40.0
    assert wrapper.node.props.posX == 7.0


def test_stage_position_for_patch_mirrors_the_sibling_offset_and_is_none_on_an_empty_stage(editor):
    assert stage_position_for_patch(editor.graph, (5.0, 5.0)) is None
    _stage_node(editor, (0.0, 0.0), (1000.0, 800.0))
    _stage_node(editor, (100.0, 40.0), (1200.0, 880.0))

    # Stage centroid (50, 20), patch centroid (1100, 840).
    assert stage_position_for_patch(editor.graph, (1150.0, 900.0)) == (100.0, 80.0)


# ---------------------------------------------------------------------------
# What the canvas hands the Editor: a real graph editor
# ---------------------------------------------------------------------------

Layout = tuple[tuple[float, float], tuple[float, float] | None]  # (patch, stage or None for off stage)


def _laid_out(*layouts: Layout) -> Callable[[Any], None]:
    """A ``prepare`` placing the graph's nodes, in order: each in the patch, and on the stage or not."""

    def prepare(entry: Any) -> None:
        for wrapper, (patch, stage) in zip(entry.graph.node_wrappers.values(), layouts, strict=True):
            props = wrapper.node.props
            props.posX, props.posY = patch
            if stage is not None:
                props.on_stage = True
                props.stage_x, props.stage_y = stage

    return prepare


async def _editor(
    user: Any,
    studio: Studio,
    *layouts: Layout,
    view: str = "stage",
    patch_looks_at: tuple[float, float] | None = None,
    key: str = _ADD,
) -> OpenGraph:
    """An editor over one ``key`` node per layout, showing ``view``; nothing to undo.

    ``patch_looks_at`` is the centre of the patch canvas's viewport, as the browser reports it
    once the canvas has mounted; without it the patch canvas has reported none.
    """
    opened = await open_graph_editor(user, studio, nodes=[key] * len(layouts), prepare=_laid_out(*layouts))
    opened.entry.graph.force_validation()  # the studio's tick has run since the graph was made
    if patch_looks_at is not None:
        x, y = patch_looks_at
        _browser_reports_viewport(user, canvas_of(user), 1.0, 400.0 - x, 300.0 - y)  # an 800 x 600 view
    if view == "stage":
        _show(user, "stage")
        assert await eventually(lambda: _view_on_screen(user) == "stage")
    return opened


def _graph(opened: OpenGraph) -> BaseGraph:
    return opened.entry.graph


def _selection(opened: OpenGraph) -> tuple[set[str], Any]:
    edit = opened.session.context.data[EditState]
    return edit.selected_nodes, edit.active_node


def _create(user: Any, x: float, y: float, **kwargs: Any) -> None:
    browser_sends(
        user,
        NodeCreateRequestEvent(registryKey=kwargs.pop("key", _ADD), position={"x": x, "y": y}, **kwargs),
    )


def _paste_from_os(user: Any, opened: OpenGraph, ids: list[str], x: float, y: float) -> None:
    """Paste, at canvas ``(x, y)``, the OS clipboard holding a copy of ``ids``, as the browser sends it."""
    text = json.dumps(_payload(_graph(opened), ids))
    browser_sends(user, UserPasteClipboardEvent(canvasX=x, canvasY=y, clipboardText=text))


def _duplicate(user: Any, opened: OpenGraph, ids: list[str]) -> None:
    """Select ``ids`` on the canvas on screen, then press the shell's Duplicate."""
    browser_sends(user, SelectionChangedEvent(selectedNodes=ids, selectedEdges=[], activeNodeId=""))
    with user:
        opened.session.publish(Duplicate(binding_id=opened.wrapper.editor_binding_id))


def _undo_restores(opened: OpenGraph, before: set[str]) -> bool:
    return opened.entry.editor.undo() and set(_graph(opened).node_wrappers) == before


@pytest.mark.integration
@pytest.mark.anyio
async def test_a_node_made_on_the_stage_view_lands_on_stage_selected_in_one_step(studio_user, studio):
    opened = await _editor(studio_user, studio)

    _create(studio_user, 500.0, 340.0)

    (node_id,) = _new_ids(_graph(opened), set())
    _assert_on_stage(_graph(opened), node_id, 300.0, 140.0)
    selected, active = _selection(opened)
    assert selected == {node_id}
    assert active is not None
    assert active.node_id == node_id
    assert _undo_restores(opened, set())


@pytest.mark.integration
@pytest.mark.anyio
async def test_a_node_made_on_the_patch_view_stays_in_the_patch(studio_user, studio):
    opened = await _editor(studio_user, studio, view="patch")

    _create(studio_user, 500.0, 340.0)

    (node_id,) = _new_ids(_graph(opened), set())
    _assert_patch(_graph(opened), node_id, 500.0, 340.0)


@pytest.mark.integration
@pytest.mark.anyio
async def test_a_node_made_on_an_empty_stage_lands_where_the_patch_view_looks(studio_user, studio):
    opened = await _editor(studio_user, studio, ((10.0, 10.0), None), patch_looks_at=(2000.0, 1500.0))
    before = set(_graph(opened).node_wrappers)

    _create(studio_user, 500.0, 340.0)

    (node_id,) = _new_ids(_graph(opened), before)
    _assert_on_stage(_graph(opened), node_id, 300.0, 140.0, patch=(2000.0, 1500.0))


@pytest.mark.integration
@pytest.mark.anyio
async def test_a_node_dropped_from_a_dragged_link_on_the_stage_lands_on_stage_linked(studio_user, studio):
    """A drag from a pin, dropped on the empty stage, opens the menu; the node made there is wired to it.

    On the stage only annotation links are drawn, so the drag starts at an Annotation's side.
    """
    opened = await _editor(studio_user, studio, ((0.0, 0.0), (0.0, 0.0)), key=_ANNOTATION)
    (source,) = opened.nodes
    wrapper = _graph(opened).get_node_wrapper(source)
    assert wrapper is not None
    (pin,) = [p for p in NodeInstanceInspector(wrapper.node).ports() if p.id == "right_0"]
    pending = {
        "pin_id": pin.id,
        "node_id": source,
        "pin_dir": pin.direction,
        "wire": pin.wire_type,
        "type": list(pin.stored_chain),
    }

    _create(studio_user, 260.0, 240.0, key=_ANNOTATION, pending_connection=pending)

    (node_id,) = _new_ids(_graph(opened), {source})
    assert _props(_graph(opened), node_id).get_position(STAGE) == (60.0, 40.0)
    assert _props(_graph(opened), node_id).on_stage
    ends = {(e.source_node_id, e.sink_node_id) for e in _graph(opened).edge_wrappers.values()}
    assert ends == {(source, node_id)}, "the new node is wired to the dragged pin"


@pytest.mark.integration
@pytest.mark.anyio
async def test_a_paste_on_the_stage_view_lands_on_stage_selected(studio_user, studio):
    opened = await _editor(studio_user, studio, ((100.0, 100.0), None), ((160.0, 130.0), None))
    before = set(_graph(opened).node_wrappers)

    _paste_from_os(studio_user, opened, opened.nodes, 400.0, 300.0)

    new = _new_ids(_graph(opened), before)
    new_a, new_b = _by_patch_x(_graph(opened), new)
    # No node on stage and no patch viewport: the anchor is the centroid of all nodes, (130, 115).
    _assert_on_stage(_graph(opened), new_a, 200.0, 100.0, patch=(130.0, 115.0))
    _assert_on_stage(_graph(opened), new_b, 260.0, 130.0, patch=(190.0, 145.0))
    assert _selection(opened) == (set(new), None), "a paste of several selects them with no primary"
    assert _undo_restores(opened, before)


@pytest.mark.integration
@pytest.mark.anyio
async def test_a_paste_on_an_empty_stage_lands_where_the_patch_view_looks(studio_user, studio):
    opened = await _editor(
        studio_user, studio, ((100.0, 100.0), None), ((160.0, 130.0), None), patch_looks_at=(2000.0, 1500.0)
    )
    before = set(_graph(opened).node_wrappers)

    _paste_from_os(studio_user, opened, opened.nodes, 400.0, 300.0)

    new_a, new_b = _by_patch_x(_graph(opened), _new_ids(_graph(opened), before))
    _assert_on_stage(_graph(opened), new_a, 200.0, 100.0, patch=(2000.0, 1500.0))
    _assert_on_stage(_graph(opened), new_b, 260.0, 130.0, patch=(2060.0, 1530.0))


@pytest.mark.integration
@pytest.mark.anyio
async def test_a_paste_on_the_patch_view_stays_in_the_patch(studio_user, studio):
    opened = await _editor(studio_user, studio, ((100.0, 100.0), None), view="patch")
    before = set(_graph(opened).node_wrappers)

    _paste_from_os(studio_user, opened, opened.nodes, 400.0, 300.0)

    (new_id,) = _new_ids(_graph(opened), before)
    _assert_patch(_graph(opened), new_id, 400.0, 300.0)


@pytest.mark.integration
@pytest.mark.anyio
async def test_a_duplicate_on_the_stage_view_sits_off_the_original_in_both_views(studio_user, studio):
    opened = await _editor(studio_user, studio, ((900.0, 900.0), (30.0, 50.0)))
    before = set(_graph(opened).node_wrappers)

    _duplicate(studio_user, opened, opened.nodes)

    (new_id,) = _new_ids(_graph(opened), before)
    d = DUPLICATE_OFFSET
    _assert_on_stage(_graph(opened), new_id, 30.0 + d, 50.0 + d, patch=(900.0 + d, 900.0 + d))
    selected, active = _selection(opened)
    assert selected == {new_id}
    assert active is not None, "a single copy is the primary"
    assert active.node_id == new_id
    assert _undo_restores(opened, before)


@pytest.mark.integration
@pytest.mark.anyio
async def test_a_duplicate_on_the_stage_view_ignores_where_the_patch_view_looks(studio_user, studio):
    opened = await _editor(
        studio_user,
        studio,
        ((900.0, 700.0), (30.0, 50.0)),
        ((1000.0, 760.0), (130.0, 90.0)),
        patch_looks_at=(5.0, 5.0),
    )
    before = set(_graph(opened).node_wrappers)

    _duplicate(studio_user, opened, opened.nodes)

    new_a, new_b = _by_patch_x(_graph(opened), _new_ids(_graph(opened), before))
    d = DUPLICATE_OFFSET
    _assert_on_stage(_graph(opened), new_a, 30.0 + d, 50.0 + d, patch=(900.0 + d, 700.0 + d))
    _assert_on_stage(_graph(opened), new_b, 130.0 + d, 90.0 + d, patch=(1000.0 + d, 760.0 + d))


@pytest.mark.integration
@pytest.mark.anyio
async def test_a_duplicate_on_the_patch_view_keeps_the_copies_on_stage_off_their_originals(
    studio_user, studio
):
    opened = await _editor(
        studio_user, studio, ((900.0, 700.0), (30.0, 50.0)), ((1000.0, 760.0), (130.0, 90.0)), view="patch"
    )
    before = set(_graph(opened).node_wrappers)

    _duplicate(studio_user, opened, opened.nodes)

    new_a, new_b = _by_patch_x(_graph(opened), _new_ids(_graph(opened), before))
    d = DUPLICATE_OFFSET
    _assert_on_stage(_graph(opened), new_a, 30.0 + d, 50.0 + d, patch=(900.0 + d, 700.0 + d))
    _assert_on_stage(_graph(opened), new_b, 130.0 + d, 90.0 + d, patch=(1000.0 + d, 760.0 + d))
    assert _undo_restores(opened, before)


@pytest.mark.integration
@pytest.mark.anyio
async def test_a_duplicate_on_the_patch_view_places_only_the_on_stage_copies_on_stage(studio_user, studio):
    opened = await _editor(
        studio_user, studio, ((900.0, 700.0), (30.0, 50.0)), ((400.0, 300.0), None), view="patch"
    )
    before = set(_graph(opened).node_wrappers)

    _duplicate(studio_user, opened, opened.nodes)

    new_off, new_on = _by_patch_x(_graph(opened), _new_ids(_graph(opened), before))
    d = DUPLICATE_OFFSET
    _assert_patch(_graph(opened), new_off, 400.0 + d, 300.0 + d)
    _assert_on_stage(_graph(opened), new_on, 30.0 + d, 50.0 + d, patch=(900.0 + d, 700.0 + d))


@pytest.mark.integration
@pytest.mark.anyio
async def test_a_duplicate_on_the_stage_view_clamps_a_legacy_negative_patch_corner(studio_user, studio):
    """Legacy originals sit above and left of the patch origin: the copies' patch corner clamps to (0, 0)."""
    opened = await _editor(
        studio_user, studio, ((-100.0, -80.0), (30.0, 50.0)), ((-40.0, -50.0), (130.0, 90.0))
    )
    before = set(_graph(opened).node_wrappers)

    _duplicate(studio_user, opened, opened.nodes)

    new_a, new_b = sorted(_new_ids(_graph(opened), before), key=lambda i: _props(_graph(opened), i).stage_x)
    pa, pb = (
        _props(_graph(opened), new_a).get_position(PATCH),
        _props(_graph(opened), new_b).get_position(PATCH),
    )
    assert (min(pa[0], pb[0]), min(pa[1], pb[1])) == (0.0, 0.0)
    assert (pb[0] - pa[0], pb[1] - pa[1]) == (60.0, 30.0), "the pair keeps its relative layout"
    d = DUPLICATE_OFFSET
    assert _props(_graph(opened), new_a).get_position(STAGE) == (30.0 + d, 50.0 + d)


@pytest.mark.integration
@pytest.mark.anyio
async def test_a_duplicate_on_the_patch_view_clamps_a_legacy_negative_stage_corner(studio_user, studio):
    """Legacy on-stage originals at negative stage numbers: the copies' stage corner is clamped to (0, 0)."""
    opened = await _editor(
        studio_user,
        studio,
        ((900.0, 700.0), (-60.0, -40.0)),
        ((1000.0, 760.0), (-10.0, -20.0)),
        view="patch",
    )
    before = set(_graph(opened).node_wrappers)

    _duplicate(studio_user, opened, opened.nodes)

    new_a, new_b = _by_patch_x(_graph(opened), _new_ids(_graph(opened), before))
    sa, sb = (
        _props(_graph(opened), new_a).get_position(STAGE),
        _props(_graph(opened), new_b).get_position(STAGE),
    )
    assert (min(sa[0], sb[0]), min(sa[1], sb[1])) == (0.0, 0.0)
    assert (sb[0] - sa[0], sb[1] - sa[1]) == (50.0, 20.0), "the pair keeps its relative stage layout"
    d = DUPLICATE_OFFSET
    assert _props(_graph(opened), new_a).get_position(PATCH) == (900.0 + d, 700.0 + d)


def _linked(entry: Any) -> None:
    """A ``prepare`` linking the first node to the second: data adders, or Annotations by their sides."""
    a, b = entry.graph.node_wrappers
    if entry.graph.node_wrappers[a].registry_key == _ANNOTATION:
        assert entry.editor.create_edge(a, "right_0", b, "left_0")
    else:
        assert entry.editor.create_edge(a, "result", b, "value_a")


@pytest.mark.integration
@pytest.mark.anyio
@pytest.mark.parametrize("view", ["patch", "stage"])
async def test_a_reroute_inserted_on_a_view_lands_in_that_view(studio_user, studio, view):
    """The edge menu's Insert Reroute, sent as the browser sends it at the right-click's point.

    On the stage only annotation links are drawn, so the stage's case splits one.
    """
    key = _ANNOTATION if view == "stage" else _ADD
    layouts: tuple[Layout, Layout] = (((0.0, 0.0), None), ((300.0, 0.0), None))
    if view == "stage":
        layouts = (((1000.0, 800.0), (0.0, 0.0)), ((1300.0, 800.0), (300.0, 0.0)))

    def prepare(entry: Any) -> None:
        _laid_out(*layouts)(entry)
        _linked(entry)

    opened = await open_graph_editor(studio_user, studio, nodes=[key, key], prepare=prepare)
    _graph(opened).force_validation()
    if view == "stage":
        _show(studio_user, "stage")
        assert await eventually(lambda: _view_on_screen(studio_user) == "stage")
    (edge_id,) = _graph(opened).edge_wrappers
    before = set(_graph(opened).node_wrappers)

    browser_sends(studio_user, SplitEdgeWithRerouteEvent(edge_id=edge_id, position={"x": 350.0, "y": 240.0}))

    (reroute_id,) = _new_ids(_graph(opened), before)
    assert len(_graph(opened).node_wrappers[reroute_id].node.ports) == 2, "the reroute's inlet and outlet"
    if view == "stage":
        # Stage centroid (150, 0), patch centroid (1150, 800): the reroute sits as far off both.
        _assert_on_stage(_graph(opened), reroute_id, 150.0, 40.0, patch=(1150.0, 840.0))
    else:
        _assert_patch(_graph(opened), reroute_id, 350.0, 240.0)
    assert _undo_restores(opened, before)


# ---------------------------------------------------------------------------
# Collapse to Group / Expand: the card is a new node, the interior keeps its stage props
# ---------------------------------------------------------------------------

_CARD = "haywire-core:node:GraphNode"
_INPUT = "haywire-core:node:SubgraphInputNode"
_OUTPUT = "haywire-core:node:SubgraphOutputNode"


def _stage_state(wrapper) -> tuple[bool, float, float]:
    p = wrapper.node.props
    return (p.on_stage, p.stage_x, p.stage_y)


def _collapse_fixture(editor: Editor):
    on = make_node(editor.graph, _ADD, position=(0, 0))
    off = make_node(editor.graph, _ADD, position=(200, 0))
    on.node.props.on_stage = True
    on.node.props.stage_x, on.node.props.stage_y = 30.0, 50.0
    editor.graph.create_edge_wrapper(on.node_id, "result", off.node_id, "value_a")
    card_id, reason = editor.collapse_to_group(
        node_ids=[on.node_id, off.node_id],
        card_registry_key=_CARD,
        input_registry_key=_INPUT,
        output_registry_key=_OUTPUT,
    )
    assert reason is None, reason
    assert card_id is not None
    return on, off, card_id


def _interior(editor: Editor, card_id: str, node_id: str):
    card = editor.graph.get_node_wrapper(card_id)
    assert card is not None
    sub = editor.graph.get_subgraph(card.node.subgraph_key)  # type: ignore[attr-defined]
    assert sub is not None
    wrapper = sub.get_node_wrapper(node_id)
    assert wrapper is not None
    return wrapper


def test_collapse_to_group_lands_the_card_off_stage_and_keeps_interior_stage_props(editor):
    on, off, card_id = _collapse_fixture(editor)

    card = editor.graph.get_node_wrapper(card_id)
    assert card is not None
    assert card.node.props.on_stage is False
    assert _stage_state(_interior(editor, card_id, on.node_id)) == (True, 30.0, 50.0)
    assert _stage_state(_interior(editor, card_id, off.node_id))[0] is False


def test_undo_of_collapse_restores_the_nodes_with_their_stage_props(editor):
    on, off, card_id = _collapse_fixture(editor)
    assert editor.undo()

    assert editor.graph.get_node_wrapper(card_id) is None
    restored_on = editor.graph.get_node_wrapper(on.node_id)
    restored_off = editor.graph.get_node_wrapper(off.node_id)
    assert restored_on is not None
    assert restored_off is not None
    assert _stage_state(restored_on) == (True, 30.0, 50.0)
    assert restored_off.node.props.on_stage is False


def test_expand_restores_the_interior_with_its_stage_props(editor):
    on, off, card_id = _collapse_fixture(editor)
    assert editor.expand_group(card_id)

    assert editor.graph.get_node_wrapper(card_id) is None
    expanded_on = editor.graph.get_node_wrapper(on.node_id)
    expanded_off = editor.graph.get_node_wrapper(off.node_id)
    assert expanded_on is not None
    assert expanded_off is not None
    assert _stage_state(expanded_on) == (True, 30.0, 50.0)
    assert expanded_off.node.props.on_stage is False
