"""The Ports panel mirrors a node's folds and lanes, and a row drags by its grip within its sibling group.

The expected behaviour is ``NodePortsPanel``'s docstrings (``_render_lane``, ``_on_reorder``,
``_split_lanes``) and the node declarations the tests pick:

- each sibling group (the ports of one fold, or of no fold, in one lane) is a sortable of its own,
  so SortableJS cannot drop a port into another lane or out of its fold;
- a row drags only by its grip, so a click into its widget stays a click;
- a fold's children follow its own row, once each, indented one level;
- a drop moves one port and hands the node the new order as one undo step; a later drop addresses
  the order the earlier one left, since the panel does not redraw between drops; a drop that moves
  nothing, or names a row the group does not hold, changes nothing;
- a row leads with the port's label; a swinglet, which is both an inlet and an outlet, is listed
  once, in a lane of its own.

A real graph editor holds the node (``tests/graph_editor/real_editor.py``), and the session's real
Properties editor beside it shows its Ports tab once the canvas reports the node selected. A test
drops a row as SortableJS reports the drag's end, and reads the node's ports, the undo history and
what the tab shows. The browser is the one thing outside the process; what it receives of a
sortable is the ``Sortable`` element's props (``element-id``, ``options``).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, cast

import pytest
from nicegui import ui
from nicegui.elements.sortable.sortable import Sortable
from nicegui.testing import User
from nicegui.testing.user_interaction import UserInteraction

from haybale_graph_editor.panels.properties.introspect.node_ports import NodePortsPanel
from haywire.api.workbench import hui
from haywire.ui.components.graph.event_definitions import SelectionChangedEvent
from haywire.ui.hover_tip import TIP_ATTR
from tests.graph_editor.real_editor import OpenGraph, Studio, browser_sends, open_with_inspector
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

ADD = "haybale-testing:node:AddFloatProbeNode"  # inlets value_a "Value A", value_b; outlet result
FOLDS = "haybale-testing:node:FoldProbeNode"  # config folds Solver and Advanced, an inlet fold Inputs
ANNOTATION = "haywire-core:node:AnnotationNode"  # a control inlet and outlet, and swinglets


@dataclass
class PortsTab:
    """The Ports tab of the Properties editor, showing the one node of a graph."""

    user: User
    opened: OpenGraph
    section: ui.element  # the Ports panel's section of the tab

    @property
    def node(self) -> Any:
        return self.opened.entry.graph.get_node_wrapper(self.opened.nodes[0]).node

    def grips(self) -> list[ui.icon]:
        """The drag grips the tab shows, in page order."""
        return [
            el
            for el in self.section.descendants()
            if isinstance(el, ui.icon) and el.props.get("name") == hui.icon.drag_handle
        ]

    def rows(self) -> list[tuple[str, str]]:
        """Each row in page order: ``("port", id)`` or ``("fold", label)`` (``entry_of``)."""
        return [entry_of(grip) for grip in self.grips()]

    def group_of(self, entry: str | tuple[str, str]) -> ui.element:
        """The sibling group (the container a sortable binds) of a port id's row, or ``("fold", label)``."""
        wanted = ("port", entry) if isinstance(entry, str) else entry
        (grip,) = [g for g in self.grips() if entry_of(g) == wanted]
        return _parent(_parent(_parent(grip)))

    def sortables(self) -> list[Sortable]:
        """The sortables bound to a container of the tab, as the browser receives them."""
        ids = {el.html_id: el for el in self.section.descendants()}
        assert self.user.client is not None
        return [
            el
            for el in self.user.client.elements.values()
            if isinstance(el, Sortable) and el.props["element-id"] in ids
        ]

    def sortable_of(self, group: ui.element) -> Sortable:
        (found,) = [s for s in self.sortables() if s.props["element-id"] == group.html_id]
        return found

    def drop(self, group: ui.element, old_index: int, new_index: int) -> None:
        """Drop ``group``'s row at ``old_index`` at ``new_index``, as SortableJS reports the drag's end."""
        rows = group.default_slot.children
        args = {
            "item_id": rows[min(old_index, len(rows) - 1)].id,
            "from_id": group.id,
            "to_id": group.id,
            "old_index": old_index,
            "new_index": new_index,
        }
        UserInteraction(self.user, {group}, None).trigger("sortend", args)


def _parent(element: Any) -> Any:
    return element.parent_slot.parent


def row_of(grip: ui.element) -> ui.element:
    """The body of the row ``grip`` drags: the column beside the grip."""
    (body,) = [el for el in _parent(grip).default_slot.children if el is not grip]
    return body


def entry_of(grip: ui.element) -> tuple[str, str]:
    """The row ``grip`` drags: ``("port", id)`` from its name's hover tip, or ``("fold", label)``."""
    body = row_of(grip)
    tipped = [el for el in body.descendants() if TIP_ATTR in el.props]
    if tipped:
        return ("port", str(tipped[0].props[TIP_ATTR]))
    (label,) = [el for el in body.descendants() if isinstance(el, ui.label)]
    return ("fold", label.text)


async def ports_tab(user: User, studio: Studio, node: str, prepare: Any = None) -> PortsTab:
    """A graph holding one ``node``, selected on the canvas, its Ports tab shown; nothing to undo."""
    opened, inspector = await open_with_inspector(user, studio, nodes=[node], prepare=prepare)
    opened.entry.editor.history_manager.clear()  # as opened from its file
    node_id = opened.nodes[0]
    browser_sends(
        user, SelectionChangedEvent(selectedNodes=[node_id], selectedEdges=[], activeNodeId=node_id)
    )
    await inspector.show(user, hui.icon.node_ports)
    assert await eventually(lambda: inspector.section(NodePortsPanel) is not None)
    return PortsTab(user=user, opened=opened, section=inspector.section(NodePortsPanel))


def _inlets(tab: PortsTab) -> list[str]:
    """The node's inlets, in the order the node keeps them."""
    ports = tab.node.ports
    return sorted((pid for pid, p in ports.items() if p.is_inlet()), key=lambda pid: ports[pid].order)


# =============================================================================
# Sibling groups and grips
# =============================================================================


async def test_each_sibling_group_drags_in_a_sortable_of_its_own(user, studio):
    """A shared group name is what would let SortableJS drop a port into another lane, or out of its fold.

    The Fold Probe's six sibling groups: the config lane's folds, each config fold's port, the inlet
    lane's fold, that fold's two inlets, and the outlet lane's port.
    """
    tab = await ports_tab(user, studio, FOLDS)

    groups = [s.options.get("group") for s in tab.sortables()]

    assert len(groups) == 6
    assert len(set(groups)) == 6
    assert (
        tab.sortable_of(tab.group_of("substeps")).options["group"]
        != tab.sortable_of(tab.group_of("a")).options["group"]
    )


async def test_every_row_has_a_grip(user, studio):
    """The grip is what says a row drags."""
    tab = await ports_tab(user, studio, ADD)

    assert sorted(entry for _kind, entry in tab.rows()) == sorted(tab.node.ports)


async def test_a_row_drags_only_by_its_grip(user, studio):
    """A drag from anywhere on the row would swallow every click into its widget."""
    tab = await ports_tab(user, studio, ADD)
    sortable = tab.sortable_of(tab.group_of("value_a"))

    handle = sortable.options.get("handle")
    assert handle is not None
    assert handle.startswith(".")
    marked = [el for el in tab.section.descendants() if handle[1:] in el.classes]
    assert marked
    assert marked == tab.grips()


# =============================================================================
# Folds
# =============================================================================


async def test_each_folds_children_follow_that_fold_once(user, studio):
    """Children drawn after the last fold, or both inline and again after it, would misreport the card."""
    tab = await ports_tab(user, studio, FOLDS)
    names = [el.props[TIP_ATTR] for el in tab.section.descendants() if TIP_ATTR in el.props]

    assert names == ["substeps", "epsilon", "a", "b", "out"], "each port's name once, in its fold's order"
    assert tab.rows() == [
        ("fold", "Solver"),
        ("port", "substeps"),
        ("fold", "Advanced"),
        ("port", "epsilon"),
        ("fold", "Inputs"),
        ("port", "a"),
        ("port", "b"),
        ("port", "out"),
    ]


async def test_a_fold_child_is_indented_below_its_fold(user, studio):
    tab = await ports_tab(user, studio, FOLDS)

    def indent(group: ui.element) -> int:
        return int(str(group.style.get("padding-left", "0px")).removesuffix("px"))

    assert indent(tab.group_of("substeps")) > indent(tab.group_of(("fold", "Solver")))
    assert indent(tab.group_of("a")) > indent(tab.group_of("out"))


# =============================================================================
# Drops
# =============================================================================


async def test_consecutive_drops_each_move_the_row_where_it_now_is(user, studio):
    """The panel does not redraw between drops, so a drop read against the first draw's order is stale."""
    tab = await ports_tab(user, studio, ADD)
    first, second = _inlets(tab)
    group = tab.group_of(first)

    tab.drop(group, 1, 0)
    assert _inlets(tab) == [second, first]

    tab.drop(group, 1, 0)
    assert _inlets(tab) == [first, second]


async def test_a_drop_that_moves_nothing_leaves_the_order_and_the_history_alone(user, studio):
    tab = await ports_tab(user, studio, ADD)
    before = _inlets(tab)

    tab.drop(tab.group_of(before[0]), 1, 1)

    assert _inlets(tab) == before
    assert not tab.opened.entry.editor.can_undo()


async def test_a_drop_naming_a_row_the_group_does_not_hold_changes_nothing(user, studio):
    """A stale index, from a panel redrawn mid-gesture, must not move another row or raise."""
    tab = await ports_tab(user, studio, ADD)
    before = _inlets(tab)
    raised: list[Exception] = []
    assert user.client is not None
    user.client.on_exception(raised.append)  # what the page's handlers raise

    tab.drop(tab.group_of(before[0]), 5, 0)

    assert raised == []
    assert _inlets(tab) == before
    assert not tab.opened.entry.editor.can_undo()


# =============================================================================
# Rows and lanes
# =============================================================================


async def test_a_row_leads_with_the_ports_label_not_its_id(user, studio):
    """The id moves to the name's hover tip."""
    tab = await ports_tab(user, studio, ADD)
    (name,) = [el for el in tab.section.descendants() if el.props.get(TIP_ATTR) == "value_a"]

    assert cast(ui.label, name).text == "Value A"
    assert "value_a" not in [el.text for el in tab.section.descendants() if isinstance(el, ui.label)]


async def test_a_swinglet_is_listed_once_in_a_lane_of_its_own(user, studio):
    """A swinglet is both an inlet and an outlet; the panel files it once, apart from both."""
    tab = await ports_tab(user, studio, ANNOTATION)
    ports = tab.node.ports
    swinglets = [pid for pid, p in ports.items() if p.is_swinglet()]
    (inlet,) = [pid for pid, p in ports.items() if p.is_inlet() and not p.is_swinglet()]
    (outlet,) = [pid for pid, p in ports.items() if p.is_outlet() and not p.is_swinglet()]
    assert swinglets

    listed = [entry for kind, entry in tab.rows() if kind == "port"]
    assert sorted(listed) == sorted(ports)
    lane = tab.group_of(swinglets[0])
    assert all(tab.group_of(pid) is lane for pid in swinglets)
    assert lane is not tab.group_of(inlet)
    assert lane is not tab.group_of(outlet)
