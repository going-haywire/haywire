"""Port reorder and edge propagation: undoable edits of the graph's structure, refused below edit.

Both need level mode edit, which a lock takes away even from an admin. A real graph editor
(``tests/graph_editor/real_editor.py``) holds two adders joined by an edge, with the session's
real Properties editor beside it. A test drags a port's row in the Ports tab (the drop
``SortableJS`` reports), flips the switch of the Edge tab, or clicks the Propagation row of the
edge's right-click menu, and reads the node's ports, the edge and the undo history.

The browser greys what a level mode refuses, but the server is the gate: a client can send a
drop or a click on any element it was given, so a refused one is sent as the browser would.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from nicegui import ui
from nicegui.testing.user_interaction import UserInteraction

from haybale_graph_editor.panels.properties.introspect.edge import EdgePropagationPanel
from haybale_graph_editor.panels.properties.introspect.node_ports import NodePortsPanel
from haybale_graph_editor.surfaces.edge import EdgeInspector
from haywire.api.workbench import hui
from haywire.core.access import AccessTier, access_provider, set_access_provider
from haywire.core.signals import ToggleLock
from haywire.core.types.enums import Propagation
from haywire.ui.components.graph.event_definitions import ContextMenuEdgeEvent, SelectionChangedEvent
from haywire.ui.components.popup.popup import Popup
from tests.access_stubs import TierStub
from tests.graph_editor.real_editor import Inspector, OpenGraph, browser_sends, open_with_inspector
from tests.graph_editor.test_canvas_event_gating import _open_popups
from tests.graph_editor.test_selection_toolbar_provider import _icon_of, _is_row
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_ADD = "haybale-testing:node:AddFloatProbeNode"
_AT: dict[str, Any] = {"screenX": 1, "screenY": 2, "canvasX": 3, "canvasY": 4}


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def tier() -> Iterator[Any]:
    """Set the principal's tier for the rest of the test: ``tier(AccessTier.VIEW)``; restored after."""
    previous = access_provider()
    yield lambda t: set_access_provider(TierStub(lambda _name: t))
    set_access_provider(previous)


def _wired(entry: Any) -> None:
    """A ``prepare`` joining the first adder's result to the second's first value."""
    a, b = entry.graph.node_wrappers
    assert entry.editor.create_edge(a, "result", b, "value_a")


async def _opened(user: Any, studio: Any) -> tuple[OpenGraph, Inspector]:
    """Two adders joined by an edge, the Properties editor beside them; nothing to undo."""
    opened, inspector = await open_with_inspector(user, studio, nodes=[_ADD, _ADD], prepare=_wired)
    opened.entry.graph.force_validation()  # the studio's tick has run since the graph was made
    opened.entry.editor.history_manager.clear()  # as opened from its file
    return opened, inspector


def _lock(user: Any, opened: OpenGraph) -> None:
    """Lock the level on screen, as the shell's lock command does."""
    with user:
        opened.session.publish(ToggleLock(binding_id=opened.wrapper.editor_binding_id))


def _edge(opened: OpenGraph) -> Any:
    (edge,) = opened.entry.graph.edge_wrappers.values()
    return edge


# ---------------------------------------------------------------------------
# port reorder
# ---------------------------------------------------------------------------


def _node(opened: OpenGraph) -> Any:
    return opened.entry.graph.get_node_wrapper(opened.nodes[0]).node


def _inlets(opened: OpenGraph) -> list[str]:
    """The first adder's inlets, in the order the node keeps them."""
    ports = _node(opened).ports
    return sorted((pid for pid, p in ports.items() if p.is_inlet()), key=lambda pid: ports[pid].order)


async def _ports_tab(user: Any, studio: Any) -> tuple[OpenGraph, Inspector]:
    opened, inspector = await _opened(user, studio)
    node = opened.nodes[0]
    browser_sends(user, SelectionChangedEvent(selectedNodes=[node], selectedEdges=[], activeNodeId=node))
    await inspector.show(user, hui.icon.node_ports)
    assert await eventually(lambda: inspector.section(NodePortsPanel) is not None)
    return opened, inspector


def _parent(element: Any) -> Any:
    return element.parent_slot.parent


def _inlet_rows(opened: OpenGraph, inspector: Inspector) -> Any:
    """The sortable group holding the inlets' rows: the parent of the rows whose grips the panel drew."""
    labels = {port.label for pid, port in _node(opened).ports.items() if pid in _inlets(opened)}
    grips = [
        el
        for el in inspector.section(NodePortsPanel).descendants()
        if isinstance(el, ui.icon) and el.props.get("name") == hui.icon.drag_handle
    ]
    groups = {id(_parent(_parent(_parent(grip)))): _parent(_parent(_parent(grip))) for grip in grips}
    (group,) = [
        g
        for g in groups.values()
        if {el.text for el in g.descendants() if isinstance(el, ui.label)} >= labels
        and len(g.default_slot.children) == len(labels)
    ]
    return group


def _drop_last_first(user: Any, group: Any) -> None:
    """Drop the group's last row at its top, as SortableJS reports the drag's end."""
    rows = group.default_slot.children
    last = len(rows) - 1
    args = {
        "item_id": rows[last].id,
        "from_id": group.id,
        "to_id": group.id,
        "old_index": last,
        "new_index": 0,
    }
    UserInteraction(user, {group}, None).trigger("sortend", args)


async def test_a_port_drag_reorders_the_inlets_in_one_undo_step(studio_user, studio):
    opened, inspector = await _ports_tab(studio_user, studio)
    before = _inlets(opened)
    assert len(before) >= 2

    _drop_last_first(studio_user, _inlet_rows(opened, inspector))

    assert _inlets(opened) == [before[-1], *before[:-1]]
    assert opened.entry.editor.undo()
    assert _inlets(opened) == before
    assert not opened.entry.editor.can_undo()


async def test_a_port_drag_writes_nothing_for_an_operator(studio_user, studio, tier):
    tier(AccessTier.OPERATE)
    opened, inspector = await _ports_tab(studio_user, studio)
    before = _inlets(opened)

    _drop_last_first(studio_user, _inlet_rows(opened, inspector))

    assert _inlets(opened) == before
    assert not opened.entry.editor.can_undo()


async def test_a_port_drag_writes_nothing_on_a_locked_level(studio_user, studio):
    """A lock refuses the structure even to an admin."""
    opened, inspector = await _ports_tab(studio_user, studio)
    before = _inlets(opened)
    _lock(studio_user, opened)

    _drop_last_first(studio_user, _inlet_rows(opened, inspector))

    assert _inlets(opened) == before
    assert not opened.entry.editor.can_undo()


# ---------------------------------------------------------------------------
# the Edge tab's switch
# ---------------------------------------------------------------------------


async def _edge_tab(user: Any, studio: Any) -> tuple[OpenGraph, Inspector]:
    opened, inspector = await _opened(user, studio)
    edge = _edge(opened).edge_id
    browser_sends(user, SelectionChangedEvent(selectedNodes=[], selectedEdges=[edge], activeEdgeId=edge))
    await inspector.show(user, EdgeInspector.presentation.icon)
    assert await eventually(lambda: inspector.section(EdgePropagationPanel) is not None)
    return opened, inspector


def _switch(inspector: Inspector) -> Any:
    (switch,) = [
        el for el in inspector.section(EdgePropagationPanel).descendants() if isinstance(el, ui.switch)
    ]
    return switch


async def test_the_switch_switches_the_edge_both_ways_one_undo_step_each(studio_user, studio):
    opened, inspector = await _edge_tab(studio_user, studio)
    edge = _edge(opened)
    assert edge.propagation is Propagation.EAGER

    UserInteraction(studio_user, {_switch(inspector)}, None).click()
    assert edge.propagation is Propagation.LAZY
    opened.entry.editor.add_fence()  # the next click comes later than the history's grouping window
    UserInteraction(studio_user, {_switch(inspector)}, None).click()
    assert edge.propagation is Propagation.EAGER

    assert opened.entry.editor.undo()
    assert edge.propagation is Propagation.LAZY
    assert opened.entry.editor.undo()
    assert edge.propagation is Propagation.EAGER
    assert not opened.entry.editor.can_undo()


async def test_the_switch_writes_nothing_for_a_viewer(studio_user, studio, tier):
    tier(AccessTier.VIEW)
    opened, inspector = await _edge_tab(studio_user, studio)
    switch = _switch(inspector)

    UserInteraction(studio_user, {switch}, None).click()

    assert _edge(opened).propagation is Propagation.EAGER
    assert switch.value is False, "the switch shows the edge's mode again"


async def test_the_switch_writes_nothing_on_a_locked_level(studio_user, studio):
    opened, inspector = await _edge_tab(studio_user, studio)
    _lock(studio_user, opened)
    switch = _switch(inspector)

    UserInteraction(studio_user, {switch}, None).click()

    assert _edge(opened).propagation is Propagation.EAGER
    assert switch.value is False, "the switch shows the edge's mode again"
    assert not opened.entry.editor.can_undo()


# ---------------------------------------------------------------------------
# the edge menu's Propagation row
# ---------------------------------------------------------------------------


async def _edge_menu(user: Any, opened: OpenGraph) -> Popup:
    edge = _edge(opened).edge_id
    browser_sends(user, SelectionChangedEvent(selectedNodes=[], selectedEdges=[edge], activeEdgeId=edge))
    browser_sends(user, ContextMenuEdgeEvent(**_AT, edge_id=edge))
    assert await eventually(lambda: len(_open_popups(user)) == 1)
    (menu,) = _open_popups(user)
    return menu


def _propagation_row(menu: Popup) -> Any:
    """The row naming the edge's mode, by its icon: eager's bolt or lazy's umbrella."""
    (row,) = [
        el
        for el in menu.descendants()
        if _is_row(el) and _icon_of(el) in (hui.icon.edge_eager, hui.icon.edge_lazy)
    ]
    return row


async def test_the_menu_row_switches_the_edge_and_names_its_new_mode(studio_user, studio):
    opened, _inspector = await _opened(studio_user, studio)
    edge = _edge(opened)
    row = _propagation_row(await _edge_menu(studio_user, opened))
    assert _icon_of(row) == hui.icon.edge_eager

    UserInteraction(studio_user, {row}, None).click()

    assert edge.propagation is Propagation.LAZY
    assert _icon_of(row) == hui.icon.edge_lazy, "the menu stays open, showing the new mode"
    opened.entry.editor.add_fence()  # the next click comes later than the history's grouping window
    UserInteraction(studio_user, {row}, None).click()
    assert edge.propagation is Propagation.EAGER, "a second click switches back"
    assert opened.entry.editor.undo()
    assert edge.propagation is Propagation.LAZY, "each click is one undo step"


async def test_a_menu_row_clicked_after_a_lock_writes_nothing(studio_user, studio):
    """A lock closes the open menu, but the row stays on the page for a click already on its way."""
    opened, _inspector = await _opened(studio_user, studio)
    row = _propagation_row(await _edge_menu(studio_user, opened))
    _lock(studio_user, opened)
    assert _open_popups(studio_user) == [], "the lock closed the menu"

    UserInteraction(studio_user, {row}, None).click()

    assert _edge(opened).propagation is Propagation.EAGER
    assert not opened.entry.editor.can_undo()
