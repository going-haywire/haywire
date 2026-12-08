"""The toolbar's Appearance dropdown: SelectionToolbar -> NodeAppearance.

The nesting itself is ordinary (ADR-0029, same as the Rebuild submenu); what is
worth pinning is what makes *this* one a dropdown rather than a menu — a
content surface whose rows are the live ``appearance`` slice of the node's own
props bag, gated on there being a node at all.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from haybale_graph_editor.panels.graph.toolbar.appearance import (
    AppearanceToolbarPanel,
    NodeAppearancePanel,
)
from haywire.core.library.identity import LibraryIdentity
from haywire.core.node.properties import NodeProperties
from haywire.ui.panel import PanelRegistry

_FAKE_LIBRARY_IDENTITY = LibraryIdentity(
    label="graph editor test",
    version="0.0.1",
    folder_path="/tmp/appearance-dropdown-test",
    module_name="haybale_graph_editor",
    name="graph_editor",
)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def user() -> AsyncGenerator[User, None]:
    async with user_simulation() as u:
        yield u


def _node(*, reroute: bool = False):
    behavior = SimpleNamespace(is_reroute_node=reroute)
    return SimpleNamespace(props=NodeProperties(), behavior=behavior)


def _ctx(with_node=False, *, nodes=None, edges=()):  # untyped stand-in for SessionContext
    """A selection of *nodes* (id -> node) and edge ids; ``with_node`` selects one plain node."""
    if nodes is None:
        nodes = {"n1": _node()} if with_node else {}
    graph = SimpleNamespace(
        get_node_wrapper=lambda node_id: SimpleNamespace(node=nodes[node_id]) if node_id in nodes else None,
        get_edge_wrapper=lambda _edge_id: None,
    )
    edit = SimpleNamespace(
        active_node=None,
        active_graph=graph,
        active_route=MagicMock(),  # a level is open; the form draws only with a route
        selected_nodes=set(nodes),
        selected_edges=set(edges),
    )
    data = MagicMock()
    data.__getitem__.return_value = edit
    return SimpleNamespace(
        data=data,
        app=MagicMock(),
        session_id="t",
        can_access=lambda required: True,
        developer_mode=False,
    )


def _registry() -> PanelRegistry:
    registry = PanelRegistry()
    registry._register_class(NodeAppearancePanel, _FAKE_LIBRARY_IDENTITY)
    return registry


# ---------------------------------------------------------------------------
# Wiring
# ---------------------------------------------------------------------------


def test_it_polls_for_a_node_not_merely_a_selection():
    """SelectionToolbar.poll is "something is selected", which an edges-only
    selection satisfies — there is nothing to style without a node.
    """
    assert AppearanceToolbarPanel.poll(_ctx(with_node=True)) is True
    assert AppearanceToolbarPanel.poll(_ctx(edges=["e1"])) is False
    assert NodeAppearancePanel.poll(_ctx(edges=["e1"])) is False


# ---------------------------------------------------------------------------
# What it renders
# ---------------------------------------------------------------------------
