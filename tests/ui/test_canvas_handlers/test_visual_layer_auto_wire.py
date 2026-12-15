"""A node made from a dragged link is wired to the pin the drag started at.

The browser sends the new node's request with the dragged pin's metadata (``pending_connection``),
as the canvas does when a link dropped on empty canvas opens the menu or the search. The new node
is wired through its first port that takes the dragged pin's wire, with the dragged pin at the
end its direction gives; when no port takes the wire, the edge goes to the new node's ghost pin.
A real graph editor (``tests/graph_editor/real_editor.py``) receives the request, and the test
reads the edges of the graph.
"""

from __future__ import annotations

from typing import Any

import pytest

from haywire.core.node.inspector import NodeInstanceInspector
from haywire.ui.components.graph.event_definitions import NodeCreateRequestEvent
from tests.graph_editor.real_editor import OpenGraph, browser_sends, open_graph_editor

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_ADD = "haybale-testing:node:AddFloatProbeNode"  # inlets value_a, value_b; outlet result (FLOAT)
_SWINGLET = "haybale-testing:node:SwingletPassProbeNode"  # FLOAT swinglet s
_CONTROL_SWINGLET = "haybale-testing:node:SwingletControlProbeNode"  # EXEC swinglet flow


def _dragged_from(opened: OpenGraph, node_id: str, pin_id: str) -> dict[str, Any]:
    """The ``pending_connection`` the canvas sends for a link dragged from ``pin_id`` of ``node_id``."""
    wrapper = opened.entry.graph.get_node_wrapper(node_id)
    (pin,) = [p for p in NodeInstanceInspector(wrapper.node).ports() if p.id == pin_id]
    return {
        "pin_id": pin.id,
        "node_id": node_id,
        "pin_dir": pin.direction,
        "wire": pin.wire_type,
        "data_type": "",
        "type": list(pin.stored_chain),
    }


def _drop_new_node(user: Any, opened: OpenGraph, key: str, pending: dict[str, Any]) -> str:
    """Make a ``key`` node from the dragged link ``pending``, as the browser asks; return its id."""
    before = set(opened.entry.graph.node_wrappers)
    browser_sends(
        user,
        NodeCreateRequestEvent(registryKey=key, position={"x": 400, "y": 200}, pending_connection=pending),
    )
    (new,) = set(opened.entry.graph.node_wrappers) - before
    return new


def _edges(opened: OpenGraph) -> set[tuple[str, str, str, str]]:
    """Every edge of the graph as ``(source node, outlet, sink node, inlet)``."""
    return {
        (e.source_node_id, e.outlet_port_id, e.sink_node_id, e.inlet_port_id)
        for e in opened.entry.graph.edge_wrappers.values()
    }


async def test_a_link_dragged_from_an_outlet_feeds_the_new_nodes_first_fitting_inlet(studio_user, studio):
    opened = await open_graph_editor(studio_user, studio, nodes=[_ADD])
    (source,) = opened.nodes

    new = _drop_new_node(studio_user, opened, _ADD, _dragged_from(opened, source, "result"))

    assert _edges(opened) == {(source, "result", new, "value_a")}


async def test_a_link_dragged_from_an_inlet_is_fed_by_the_new_nodes_outlet(studio_user, studio):
    opened = await open_graph_editor(studio_user, studio, nodes=[_ADD])
    (sink,) = opened.nodes

    new = _drop_new_node(studio_user, opened, _ADD, _dragged_from(opened, sink, "value_b"))

    assert _edges(opened) == {(new, "result", sink, "value_b")}


async def test_a_link_dragged_from_a_swinglet_feeds_the_new_node(studio_user, studio):
    """A dragged swinglet is the outlet end, as a drop from it onto another swinglet makes it."""
    opened = await open_graph_editor(studio_user, studio, nodes=[_SWINGLET])
    (source,) = opened.nodes

    new = _drop_new_node(studio_user, opened, _ADD, _dragged_from(opened, source, "s"))

    assert _edges(opened) == {(source, "s", new, "value_a")}


async def test_a_link_no_port_takes_goes_to_the_new_nodes_ghost_pin(studio_user, studio):
    """The wire is checked: an exec link is not wired to a float inlet, though the direction fits."""
    opened = await open_graph_editor(studio_user, studio, nodes=[_CONTROL_SWINGLET])
    (source,) = opened.nodes

    new = _drop_new_node(studio_user, opened, _ADD, _dragged_from(opened, source, "flow"))

    assert _edges(opened) == {(source, "flow", new, "root_in")}
