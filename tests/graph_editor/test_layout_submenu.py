"""The "Layout" and "Select" submenus of ``SelectionMenu``, and "Arrange All" on the canvas menu.

Rendered through the real ``render_panel`` + ``PanelRegistry``, as ``test_arrange_submenu.py``
does for the stacking-order "Arrange" submenu.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest
from nicegui import ui
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from haybale_graph_editor.editors.graph_canvas.handlers.context_menu import SessionContextMenuProvider
from haybale_graph_editor.editors.graph_canvas.handlers.selection import SelectionHandlers
from haybale_graph_editor.panels.graph.menu.selection.layout import (
    ArrangeDownstreamMenuPanel,
    ArrangeFlowMenuPanel,
    ArrangeUpstreamMenuPanel,
    SelectDownstreamMenuPanel,
    SelectUpstreamMenuPanel,
)
from haybale_graph_editor.states.edit_state import EditState
from haywire.core.graph.arrange import ArrangeScope
from haywire.core.library.identity import LibraryIdentity
from haywire.core.node.layout import STAGE
from haywire.ui import elements as hui
from haywire.ui.components.graph.event_definitions import (
    SelectConnectedEvent,
)
from haywire.ui.panel import BasePanel, PanelRegistry
from haywire.ui.panel.host_rendering import render_panel
from haywire.ui.panel.layout import PanelLayout

_FAKE_LIBRARY_IDENTITY = LibraryIdentity(
    label="graph editor test",
    version="0.0.1",
    folder_path="/tmp/layout-submenu-test",
    module_name="haybale_graph_editor",
    name="graph_editor",
)

_ARRANGE: list[tuple[type[BasePanel], str, ArrangeScope]] = [
    (ArrangeFlowMenuPanel, ArrangeFlowMenuPanel.row_label, ArrangeScope.FLOW),
    (ArrangeDownstreamMenuPanel, ArrangeDownstreamMenuPanel.row_label, ArrangeScope.DOWNSTREAM),
    (ArrangeUpstreamMenuPanel, ArrangeUpstreamMenuPanel.row_label, ArrangeScope.UPSTREAM),
]
_SELECT: list[tuple[type[BasePanel], str, ArrangeScope]] = [
    (SelectDownstreamMenuPanel, SelectDownstreamMenuPanel.row_label, ArrangeScope.DOWNSTREAM),
    (SelectUpstreamMenuPanel, SelectUpstreamMenuPanel.row_label, ArrangeScope.UPSTREAM),
]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def user() -> AsyncGenerator[User, None]:
    async with user_simulation() as u:
        yield u


def _ctx(nodes: set[str], edges: set[str] = frozenset()):  # type: ignore[assignment]
    graph = SimpleNamespace(get_node_wrapper=lambda nid: SimpleNamespace() if nid in nodes else None)
    edit = SimpleNamespace(
        selected_nodes=set(nodes), selected_edges=set(edges), active_node=None, active_graph=graph
    )
    data = MagicMock()
    data.__getitem__.side_effect = lambda key: edit if key is EditState else MagicMock()
    return SimpleNamespace(data=data, app=MagicMock(), session_id="t", can_access=lambda required: True)


def _registry() -> PanelRegistry:
    registry = PanelRegistry()
    for cls, _, _ in (*_ARRANGE, *_SELECT):
        registry._register_class(cls, _FAKE_LIBRARY_IDENTITY)
    return registry


def _labels(element: ui.element) -> list[str]:
    return [t for c in element.descendants() if isinstance(t := getattr(c, "text", None), str) and t]


def _click_row(element: ui.element, label: str) -> None:
    """Fire the click listener of the menu row whose label is ``label``."""
    for row in element.descendants():
        if "hw-menu-row" not in row._classes or _labels(row)[:1] != [label]:
            continue
        handlers = [lst.handler for lst in row._event_listeners.values() if lst.type == "click"]
        assert handlers, f"{label!r} row has no click handler"
        handler = handlers[0]
        assert handler is not None
        handler(None)
        return
    raise AssertionError(f"no menu row labelled {label!r}")


async def _render(user: User, host, nodes: set[str], stub: Any, *, disabled: bool = False) -> PanelLayout:
    captured: dict[str, PanelLayout] = {}

    @ui.page("/")
    def page() -> None:
        with hui.open_flyout_group():
            layout = PanelLayout(ui.column())
            render_panel(
                host, _ctx(nodes), layout, actions_host=stub, registry=_registry(), disabled=disabled
            )
            captured["layout"] = layout

    await user.open("/")
    return captured["layout"]


# ---------------------------------------------------------------------------
# Rows
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Providers and handlers
# ---------------------------------------------------------------------------


def _provider() -> Any:
    provider: Any = object.__new__(SessionContextMenuProvider)
    provider._context = _ctx({"a"})
    provider._emit = MagicMock()
    return provider


def _graph(locked=(), off_stage=()):
    """``a`` -> ``b`` -> ``c``; ``locked`` nodes are locked, ``off_stage`` nodes are not on stage."""

    def wrapper(n):
        props = SimpleNamespace(locked=n in locked, on_stage=n not in off_stage)
        return SimpleNamespace(node=SimpleNamespace(props=props))

    edges = {"e1": ("a", "b"), "e2": ("b", "c")}
    return SimpleNamespace(
        node_wrappers={n: wrapper(n) for n in "abc"},
        edge_wrappers={k: SimpleNamespace(source_node_id=s, sink_node_id=t) for k, (s, t) in edges.items()},
    )


def test_select_connected_replaces_the_selection_without_locked_nodes() -> None:
    handlers = SelectionHandlers(graph=_graph(locked=["c"]), route=MagicMock(), session_id="t")
    handlers.selected_edges = {"e9"}
    handlers.process_select_connected(SelectConnectedEvent(node_id="a", scope="downstream"))
    assert handlers.selected_nodes == {"b"}
    assert handlers.selected_edges == set()


def test_select_connected_in_a_stage_canvas_keeps_to_on_stage_nodes() -> None:
    handlers = SelectionHandlers(
        graph=_graph(off_stage=["b"]),
        route=MagicMock(),
        session_id="t",
        channel=STAGE,
    )
    handlers.process_select_connected(SelectConnectedEvent(node_id="c", scope="upstream"))
    assert handlers.selected_nodes == {"a"}
