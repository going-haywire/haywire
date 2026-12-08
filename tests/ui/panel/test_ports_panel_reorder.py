"""The Ports panel mirrors the fold hierarchy and drags within one sibling group."""

from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any, cast

import pytest
from nicegui import Client, ui
from nicegui.elements.sortable.sortable import Sortable
from nicegui.page import page as page_deco

from haywire.core.access import AccessTier, LevelMode
from haywire.core.graph.edit_route import EditRoute
from haywire.core.types.enums import PortOrigin

pytestmark = pytest.mark.unit


@page_deco("/_ports_panel_reorder_test")
def _noop_page() -> None:  # registration target for a headless Client
    pass


@dataclass
class _FakePort:
    """The attributes ``_render_lane`` reads off a port."""

    id: str
    label: str
    parent_fold: str | None = None
    is_fold: bool = False
    widget_key: str | None = None
    #: DECLARED so the row draws the dimmed pen, which needs no editor.
    origin: PortOrigin = PortOrigin.DECLARED
    description: str = ""
    type_cls: Any = None
    data_type: Any = None
    promoted: bool = False
    hidden: bool = False

    def should_show_widget(self) -> bool:
        return False


def _walk(element):
    yield element
    for child in element.default_slot.children:
        yield from _walk(child)


def _ctx(
    tier: AccessTier = AccessTier.EDIT,
    node: Any = None,
    mode: LevelMode = LevelMode.EDIT,
) -> Any:
    """The session context ``_render_lane`` and ``_on_reorder`` read the route from.

    ``tier`` is for the port pen, which reads it; the route's editor writes through ``node``.
    """
    from haybale_graph_editor.states.edit_state import EditState

    editor = SimpleNamespace(reorder_ports=lambda node_id, ids: node.reorder_ports(ids))
    route = EditRoute(lambda: cast(Any, editor), lambda: mode)
    edit = SimpleNamespace(active_node=None, active_route=route)
    return SimpleNamespace(can_access=tier.satisfies, data={EditState: edit})


def _render_lane(ports: list[_FakePort], lane: str = "inlet", ctx: Any = None):
    from haybale_graph_editor.panels.properties.introspect.node_ports import NodePortsPanel

    client = Client(cast(Any, _noop_page), request=None)
    with client:
        anchor = ui.column()
        with anchor:
            NodePortsPanel()._render_lane(object(), ports, lane, "n1", None, ctx or _ctx())
    return anchor


def _sortables(anchor) -> list[Sortable]:
    # make_sortable parents its controller to client.layout, not to the
    # container, so the controller is reachable only through the container.
    return [e._sortable for e in _walk(anchor) if getattr(e, "_sortable", None) is not None]


def test_sortable_group_name_is_scoped_per_sibling_group() -> None:
    """Two sibling groups must never share a sortable group name.

    A shared name is what would let SortableJS move an inlet into the outlet
    lane — a drop the model cannot represent.
    """
    from haybale_graph_editor.panels.properties.introspect.node_ports import NodePortsPanel

    a = NodePortsPanel._sortable_group("n1", "inlet", None)
    b = NodePortsPanel._sortable_group("n1", "outlet", None)
    c = NodePortsPanel._sortable_group("n1", "inlet", "solver")
    d = NodePortsPanel._sortable_group("n2", "inlet", None)
    assert len({a, b, c, d}) == 4


def test_importing_the_panel_registers_the_sortable_esm_module() -> None:
    """The importmap is written when a page is served.

    ``make_sortable`` imports the Sortable class at render time, which is after
    the page the user is looking at was built — its importmap then has no
    ``nicegui-sortable`` entry and the bare specifier fails to resolve in the
    browser. Importing the panel must be enough to register it.
    """
    from nicegui import dependencies

    import haybale_graph_editor.panels.properties.introspect.node_ports  # noqa: F401

    names = {m.name for m in dependencies.esm_modules.values()}
    assert "nicegui-sortable" in names


def _labels(anchor) -> list[str]:
    """Every rendered label, in document order."""
    return [e.text for e in _walk(anchor) if isinstance(e, ui.label) and e.text]


def _two_folds() -> list[_FakePort]:
    """Two sibling folds, one child each — the FoldProbe config lane."""
    return [
        _FakePort("solver", "Solver", is_fold=True),
        _FakePort("substeps", "Substeps", parent_fold="solver"),
        _FakePort("advanced", "Advanced", is_fold=True),
        _FakePort("epsilon", "Epsilon", parent_fold="advanced"),
    ]


def test_each_folds_children_follow_that_fold() -> None:
    """A child must sit under its OWN fold, not under the last one rendered.

    Every row leads with the port's label — a fold's and a plain port's alike —
    with the type beside it when no widget occupies that slot ("—" here, since
    these fakes carry no type).
    """
    labels = _labels(_render_lane(_two_folds(), "config"))
    assert labels.index("Substeps") < labels.index("Advanced")
    assert [t for t in labels if t != "—"] == ["Solver", "Substeps", "Advanced", "Epsilon"]


def test_sibling_folds_each_get_their_own_sortable() -> None:
    """Root plus one per fold — two folds sharing a group would let a child cross."""
    groups = {s.options["group"] for s in _sortables(_render_lane(_two_folds(), "config"))}
    assert len(groups) == 3


@dataclass
class _Drop:
    """The two indices ``_on_reorder`` reads off a ``SortableEventArguments``."""

    old_index: int
    new_index: int


class _RecordingNode:
    """A node that applies each ``reorder_ports`` call to a live id list."""

    def __init__(self, ids: list[str]) -> None:
        self.node_id = "n1"
        self.ids = list(ids)

    def reorder_ports(self, ordered_ids: list[str]) -> None:
        # Mirrors NodeData.reorder_ports for one whole sibling group: the
        # named ports take the slots the group already occupies, in order.
        self.ids = [pid for pid in ordered_ids if pid in self.ids]


def test_consecutive_drops_track_the_order_already_applied() -> None:
    """A second drag must address the order the first one produced.

    The panel does not redraw between drops, so a handler holding the ids as
    they were first *rendered* computes every later move against a stale list —
    the panel and the node card then disagree.
    """
    from haybale_graph_editor.panels.properties.introspect.node_ports import NodePortsPanel

    panel = NodePortsPanel()
    node = _RecordingNode(["a", "b", "c"])
    rendered = ["a", "b", "c"]

    # Drag "c" to the front: a b c -> c a b
    panel._on_reorder(node, rendered, _Drop(old_index=2, new_index=0), _ctx(node=node))
    assert node.ids == ["c", "a", "b"]

    # Now drag the row sitting at index 2 ("b") to the front: c a b -> b c a
    panel._on_reorder(node, rendered, _Drop(old_index=2, new_index=0), _ctx(node=node))
    assert node.ids == ["b", "c", "a"]


def test_an_out_of_range_index_is_ignored() -> None:
    """A stale index from a redrawn panel must not raise mid-gesture."""
    from haybale_graph_editor.panels.properties.introspect.node_ports import NodePortsPanel

    panel = NodePortsPanel()
    node = _RecordingNode(["a", "b"])
    panel._on_reorder(node, ["a", "b"], _Drop(old_index=5, new_index=0), _ctx(node=node))
    assert node.ids == ["a", "b"]


def test_a_row_leads_with_the_label_not_the_id() -> None:
    """The panel reads the same whether or not a port renders a widget.

    A widget row has always shown the label; a widget-less one used to lead
    with the id. Both now lead with the label, and the id moves to the row's
    tooltip.
    """
    anchor = _render_lane([_FakePort("gain_in", "Gain")])
    labels = _labels(anchor)

    assert "Gain" in labels
    assert "gain_in" not in labels
