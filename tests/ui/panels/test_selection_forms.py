"""What the selection toolbar's Appearance and Style forms edit: one element's own bag, or all at once.

The expected behaviour is the docstring of ``haybale_graph_editor.panels._selection_forms`` and of
the toolbar panels that use it (``AppearanceToolbarPanel``, ``EdgeStyleToolbarPanel``):

- one element: the form edits that element's own bag, and shows its values;
- several of one kind: the form is a neutral one, opened with defaults (for nodes, the graph's
  values, which a reset returns each node to); each change is set on every selected element and
  each reset resets every one, as one undo step, marking each node changed for the save; a change
  of the graph's own value reaching the form leaves the nodes' own values alone;
- a selection that cannot be styled together (an edge without a style among styled ones, a reroute
  among nodes) greys the form's icon, with a reason;
- every write goes through the edit route of the level on screen, so a lock refuses it.

A real graph editor (``tests/graph_editor/real_editor.py``) receives the selection and its bounds as
the canvas's Vue component sends them, and draws its toolbar; a test edits a field of the dropdown
as the browser sends a new value, and reads the bags. What a bag holds of its own is read where a
save reads it: an edge's ``style_values()``, a node's saved ``props``.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

import pytest
from nicegui import ui
from nicegui.testing import User

from haywire.api.workbench import hui
from haywire.core.graph.setting_owner import setting_owner
from haywire.core.graph.types import ChangeReason
from haywire.core.signals import ToggleLock
from haywire.core.types.enums import NodeDetail
from haywire.ui.components.graph.event_definitions import SelectionBoundsEvent, SelectionChangedEvent
from haywire.ui.components.number.drag import NumberDrag
from haywire.ui.components.popup.popup import Popup
from tests.graph_editor.real_editor import OpenGraph, Studio, browser_sends, open_graph_editor
from tests.ui.panel.on_form import choose, row_menu
from tests.ui.user_wait import eventually
from tests.ui.widget.on_page import send

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_VISUAL = "haybale-testing:node:VisualProbeNode"  # its note wire is styled (TestVisualStyle)
_ADD = "haybale-testing:node:AddFloatProbeNode"  # its float wire has no style
_REROUTE = "haywire-core:node:RerouteNode"
_ANNOTATION = "haywire-core:node:AnnotationNode"  # its arrows have a style of their own (AnnotationStyle)
_BOUNDS = SelectionBoundsEvent(left=10.0, top=200.0, right=110.0, bottom=260.0)

_PINS_ALL = NodeDetail.PINS_ALL.value
_LABELS = NodeDetail.LABELS.value
_WIDGETS = NodeDetail.WIDGETS.value

Link = tuple[int, str, int, str]  # (from node, outlet, to node, inlet), by place in the graph's nodes
_NOTES: Link = (0, "note_out", 1, "note_in")
_MORE_NOTES: Link = (1, "note_out", 2, "note_in")


async def _graph(
    user: User,
    studio: Studio,
    nodes: Sequence[str],
    links: Sequence[Link] = (),
    prepare: Callable[[Any], None] | None = None,
) -> OpenGraph:
    """A graph of ``nodes`` joined by ``links``, in an editor on screen; ``prepare`` runs before the draw."""

    def wire(entry: Any) -> None:
        ids = list(entry.graph.node_wrappers)
        for a, out, b, into in links:
            assert entry.editor.create_edge(ids[a], out, ids[b], into)
        entry.graph.force_validation()  # an edge takes its wire's style bag once the graph validates
        if prepare is not None:
            prepare(entry)

    opened = await open_graph_editor(user, studio, nodes=nodes, prepare=wire)
    opened.entry.graph.force_validation()  # the studio's tick has run since the graph was made
    opened.entry.editor.history_manager.clear()  # as opened from its file
    return opened


def _nodes(opened: OpenGraph) -> list[Any]:
    return [opened.entry.graph.get_node_wrapper(n) for n in opened.nodes]


def _edges(opened: OpenGraph) -> list[Any]:
    return list(opened.entry.graph.edge_wrappers.values())


async def _toolbar(user: User, nodes: Sequence[Any] = (), edges: Sequence[Any] = ()) -> Popup:
    """Select ``nodes`` and ``edges`` as the canvas reports a click; the toolbar over them."""
    node_ids = [n.node_id for n in nodes]
    edge_ids = [e.edge_id for e in edges]
    browser_sends(
        user,
        SelectionChangedEvent(
            selectedNodes=node_ids,
            selectedEdges=edge_ids,
            activeNodeId=node_ids[0] if node_ids else "",
            activeEdgeId=edge_ids[0] if edge_ids and not node_ids else "",
        ),
    )
    browser_sends(user, _BOUNDS)
    client = user.client
    assert client is not None

    def popups() -> list[Popup]:
        return [el for el in client.elements.values() if isinstance(el, Popup) and el.is_open]

    assert await eventually(lambda: len(popups()) == 1)
    (toolbar,) = popups()
    return toolbar


def _form_icon(toolbar: Popup) -> ui.button | None:
    """The icon that drops the form (Appearance or Style, whichever applies), live or greyed."""
    found = [
        el
        for el in toolbar.descendants()
        if isinstance(el, ui.button) and el.props.get("icon") == hui.icon.theme
    ]
    return found[0] if found else None


def _greyed(toolbar: Popup, icon: ui.button) -> bool:
    """Whether the icon is drawn greyed, with a reason (the design guide, §8).

    Greyed: under the ``hw-disabled`` wrapper and taking no pointer; the reason is the wrapper's tooltip.
    """
    assert icon.parent_slot is not None
    wrapper = icon.parent_slot.parent
    tips = [
        el
        for el in toolbar.descendants()
        if isinstance(el, ui.tooltip) and el.props.get("target") == f"#{wrapper.html_id}" and el.text
    ]
    return "hw-disabled" in wrapper.classes and icon.style.get("pointer-events") == "none" and bool(tips)


def _row(toolbar: Popup, field: str) -> ui.element:
    """The row of ``field`` in the form the icon drops."""
    icon = _form_icon(toolbar)
    assert icon is not None, "the toolbar offers the form"
    (row,) = [el for el in icon.descendants() if el.props.get("data-field") == field]
    return row


def _width(toolbar: Popup) -> NumberDrag:
    (drag,) = [el for el in _row(toolbar, "width").descendants() if isinstance(el, NumberDrag)]
    return drag


def _set_width(user: User, toolbar: Popup, value: float) -> None:
    """Set the Style form's width as the browser does once the user typed or dragged it."""
    send(user, _width(toolbar), "update:modelValue", value)


def _detail(toolbar: Popup) -> ui.select:
    (select,) = [el for el in _row(toolbar, "detail").descendants() if isinstance(el, ui.select)]
    return select


def _pick_detail(user: User, toolbar: Popup, value: str) -> None:
    """Pick ``value`` in the Appearance form's Detail, as the browser sends the option's place."""
    select = _detail(toolbar)
    send(user, select, "update:modelValue", {"value": list(select.options).index(value)})


def _saved_props(wrapper: Any) -> dict[str, Any]:
    """The node's props as a save writes them: only the values the node holds of its own."""
    return wrapper.serialize()["node_data"]["props"]["values"]


def _style_width(edge: Any) -> float:
    return float(edge.style.width)


def _set_edge_width(width: float, edge: int = 0) -> Callable[[Any], None]:
    """A ``prepare`` giving the graph's ``edge``-th edge a width of its own, as a file that saved one."""

    def prepare(entry: Any) -> None:
        target = list(entry.graph.edge_wrappers.values())[edge]
        owner = setting_owner(entry.graph, target.style)
        assert owner is not None
        assert entry.editor.set_settings([owner], "width", width)

    return prepare


def _set_node_detail(detail: str, node: int = 0) -> Callable[[Any], None]:
    """A ``prepare`` giving the graph's ``node``-th node a Detail of its own."""

    def prepare(entry: Any) -> None:
        target = list(entry.graph.node_wrappers.values())[node]
        owner = setting_owner(entry.graph, target.node.props)
        assert owner is not None
        assert entry.editor.set_settings([owner], "detail", detail)

    return prepare


def _set_graph_detail(detail: str) -> Callable[[Any], None]:
    def prepare(entry: Any) -> None:
        entry.graph.props.detail = detail

    return prepare


def _both(*prepares: Callable[[Any], None]) -> Callable[[Any], None]:
    def prepare(entry: Any) -> None:
        for each in prepares:
            each(entry)

    return prepare


# =============================================================================
# Edge Style
# =============================================================================


async def test_one_styled_edge_edits_its_own_style(user, studio):
    """The form shows the edge's own width, not a default, and writes the edge."""
    opened = await _graph(user, studio, [_VISUAL, _VISUAL], [_NOTES], prepare=_set_edge_width(4.0))
    (edge,) = _edges(opened)
    toolbar = await _toolbar(user, edges=[edge])
    assert _width(toolbar).value == 4.0

    _set_width(user, toolbar, 6.0)

    assert _style_width(edge) == 6.0


async def test_several_styled_edges_share_a_form_of_defaults_whose_change_sets_every_edge(user, studio):
    opened = await _graph(user, studio, [_VISUAL] * 3, [_NOTES, _MORE_NOTES], prepare=_set_edge_width(4.0))
    edges = _edges(opened)
    toolbar = await _toolbar(user, edges=edges)
    assert _width(toolbar).value == type(edges[0].style)().width, "the style's default, not one edge's"

    _set_width(user, toolbar, 6.0)

    assert [_style_width(e) for e in edges] == [6.0, 6.0]


async def test_a_reset_on_the_shared_form_resets_every_edge(user, studio):
    opened = await _graph(user, studio, [_VISUAL] * 3, [_NOTES, _MORE_NOTES])
    edges = _edges(opened)
    toolbar = await _toolbar(user, edges=edges)
    _set_width(user, toolbar, 6.0)
    assert all("width" in e.style_values() for e in edges)

    choose(user, row_menu(_row(toolbar, "width")).reset)

    assert [e.style_values().get("width") for e in edges] == [None, None]


async def test_an_unstyled_edge_among_styled_ones_greys_the_style_with_a_reason(user, studio):
    opened = await _graph(
        user, studio, [_VISUAL, _VISUAL, _ADD, _ADD], [_NOTES, (2, "result", 3, "value_a")]
    )
    toolbar = await _toolbar(user, edges=_edges(opened))

    icon = _form_icon(toolbar)

    assert icon is not None
    assert _greyed(toolbar, icon)
    assert not [el for el in icon.descendants() if el.props.get("data-field")], "no form to edit"


async def test_edges_of_two_style_types_grey_the_style_with_a_reason(user, studio):
    opened = await _graph(
        user, studio, [_VISUAL, _VISUAL, _ANNOTATION, _ANNOTATION], [_NOTES, (2, "right_0", 3, "left_0")]
    )
    edges = _edges(opened)
    assert len({type(e.style) for e in edges}) == 2
    toolbar = await _toolbar(user, edges=edges)

    icon = _form_icon(toolbar)

    assert icon is not None
    assert _greyed(toolbar, icon)


async def test_nodes_with_a_styled_edge_offer_neither_form(user, studio):
    """Nodes and edges share no bag to style: neither form, not even greyed."""
    opened = await _graph(user, studio, [_VISUAL, _VISUAL], [_NOTES])

    toolbar = await _toolbar(user, nodes=_nodes(opened), edges=_edges(opened))

    assert _form_icon(toolbar) is None


async def test_a_shared_change_after_the_lock_reaches_no_edge(user, studio):
    """The route reads the level's mode at the write: a lock refuses even an admin."""
    opened = await _graph(user, studio, [_VISUAL] * 3, [_NOTES, _MORE_NOTES])
    edges = _edges(opened)
    toolbar = await _toolbar(user, edges=edges)
    with user:
        opened.session.publish(ToggleLock(binding_id=opened.wrapper.editor_binding_id))

    _set_width(user, toolbar, 6.0)

    assert [e.style_values() for e in edges] == [{}, {}]


# =============================================================================
# Node Appearance
# =============================================================================


async def test_one_node_edits_its_own_props(user, studio):
    """The form shows the node's own Detail, not the graph's, and writes the node."""
    opened = await _graph(user, studio, [_ADD], prepare=_set_node_detail(_WIDGETS))
    (node,) = _nodes(opened)
    toolbar = await _toolbar(user, nodes=[node])
    assert _detail(toolbar).value == _WIDGETS

    _pick_detail(user, toolbar, _PINS_ALL)

    assert node.node.props.detail == _PINS_ALL


async def test_several_nodes_share_a_form_whose_change_sets_every_node(user, studio):
    opened = await _graph(user, studio, [_ADD, _ADD], prepare=_set_node_detail(_WIDGETS))
    nodes = _nodes(opened)
    toolbar = await _toolbar(user, nodes=nodes)

    _pick_detail(user, toolbar, _PINS_ALL)

    assert [n.node.props.detail for n in nodes] == [_PINS_ALL, _PINS_ALL]


async def test_the_shared_node_form_shows_the_graphs_value(user, studio):
    """What a reset returns each node to."""
    opened = await _graph(
        user,
        studio,
        [_ADD, _ADD],
        prepare=_both(_set_graph_detail(_PINS_ALL), _set_node_detail(_WIDGETS)),
    )
    toolbar = await _toolbar(user, nodes=_nodes(opened))

    assert _detail(toolbar).value == _PINS_ALL


async def test_a_reroute_among_the_nodes_greys_the_appearance_with_a_reason(user, studio):
    opened = await _graph(user, studio, [_ADD, _REROUTE])
    toolbar = await _toolbar(user, nodes=_nodes(opened))

    icon = _form_icon(toolbar)

    assert icon is not None
    assert _greyed(toolbar, icon)


def _lock_node(entry: Any) -> None:
    (wrapper,) = entry.graph.node_wrappers.values()
    owner = setting_owner(entry.graph, wrapper.node.props)
    assert owner is not None
    assert entry.editor.set_settings([owner], "locked", True)


@pytest.mark.parametrize(
    ("node", "prepare"), [(_REROUTE, None), (_ADD, _lock_node)], ids=["a reroute", "a locked node"]
)
async def test_a_lone_reroute_or_locked_node_offers_no_appearance(user, studio, node, prepare):
    """Neither has an appearance to edit here: not even a greyed icon."""
    opened = await _graph(user, studio, [node], prepare=prepare)

    toolbar = await _toolbar(user, nodes=_nodes(opened))

    assert _form_icon(toolbar) is None


async def test_a_graph_change_reaching_the_shared_form_leaves_the_nodes_own_values(user, studio):
    """The neutral form follows the graph's value; it must not write that to the nodes."""
    opened = await _graph(user, studio, [_ADD, _ADD], prepare=_set_node_detail(_PINS_ALL))
    nodes = _nodes(opened)
    await _toolbar(user, nodes=nodes)

    opened.entry.graph.props.detail = _LABELS  # the graph's Detail, changed in its Graph Settings

    assert _saved_props(nodes[0]).get("detail") == _PINS_ALL
    assert "detail" not in _saved_props(nodes[1])


async def test_a_shared_change_marks_every_node_changed(user, studio):
    opened = await _graph(user, studio, [_ADD, _ADD])
    nodes = _nodes(opened)
    toolbar = await _toolbar(user, nodes=nodes)
    reported: dict[str, ChangeReason] = {}
    opened.entry.graph.subscribe_to_validation(lambda result: reported.update(result.nodes))

    _pick_detail(user, toolbar, _PINS_ALL)
    opened.entry.graph.force_validation()  # the studio's tick, which reports what changed

    assert reported == {n.node_id: ChangeReason.NODE_VALUE_CHANGED for n in nodes}


async def test_a_shared_change_is_one_undo_step_for_every_node(user, studio):
    opened = await _graph(user, studio, [_ADD] * 3, prepare=_set_node_detail(_WIDGETS, node=1))
    nodes = _nodes(opened)
    toolbar = await _toolbar(user, nodes=nodes)
    editor = opened.entry.editor

    _pick_detail(user, toolbar, _PINS_ALL)

    assert [n.node.props.detail for n in nodes] == [_PINS_ALL] * 3
    assert editor.undo()
    assert [_saved_props(n).get("detail") for n in nodes] == [None, _WIDGETS, None]
    assert not editor.can_undo()
    assert editor.redo()
    assert [n.node.props.detail for n in nodes] == [_PINS_ALL] * 3
