"""TestDeleteNodeMenuPanel, the panel canon's example: shown for a selected node, it calls its host.

The expected behaviour is the panel canon's (``docs/components/panels/panel-canon.md``): the
testing library registers the panel under ``haybale-testing:panel:TestDeleteNodeMenuPanel`` on
``TestNodeMenu``, whose host provides the ``TestNodeActions`` verbs; the menu applies while a node
is selected, and clicking the panel's row deletes that node through the host.

No surface of the studio hosts ``TestNodeMenu``: the test is its host, as the canon's reader
writes one (``_NodeMenuHost``), and draws the menu on a page as a host does, for a real session's
context whose real ``EditState`` holds the selection: a node of a real graph, or none.
"""

from __future__ import annotations

import warnings
from typing import Any

import pytest
from nicegui import ui
from nicegui.testing import User

from haybale_graph_editor.states.edit_state import EditState
from haybale_testing.panels.graph.menu.node.node import TestDeleteNodeMenuPanel as DeleteNodePanel
from haybale_testing.surfaces import TestNodeActions, TestNodeMenu
from haywire.core.graph.base import BaseGraph
from haywire.core.session.context import SessionContext
from haywire.ui.elements.elements import MENU_ROW_CLASS
from haywire.ui.panel.host_rendering import partition_panels, render_panel
from haywire.ui.panel.layout import PanelLayout
from tests.conftest import make_node
from tests.ui.panel.on_form import Form, draw_form
from tests.ui.widget.on_page import click

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_ADD = "haybale-testing:node:AddFloatProbeNode"


class _NodeMenuHost:
    """What a host of the node menu hands its panels: the verbs ``TestNodeMenu.provides`` names."""

    def __init__(self) -> None:
        self.deleted: list[str] = []

    def test_delete_node(self, node_id: str) -> None:
        self.deleted.append(node_id)

    def test_copy_node(self, node_id: str) -> None: ...
    def test_redraw_node(self, node_id: str) -> None: ...
    def test_revalidate_node(self, node_id: str) -> None: ...
    def test_reset_node(self, node_id: str) -> None: ...


async def _node_menu(user: User, ctx: SessionContext, host: _NodeMenuHost) -> tuple[list[type], Form]:
    """Draw the node menu's panels as a host does; return the ones that applied, and the menu."""
    applied: list[type] = []

    def draw() -> None:
        applies, _disabled = partition_panels([DeleteNodePanel], ctx)
        applied[:] = applies
        layout = PanelLayout(ui.column())
        for panel_cls in applies:
            render_panel(panel_cls, ctx, layout, actions_host=host)

    return applied, await draw_form(user, draw)


def test_the_testing_library_registers_the_panel_on_the_node_menu_under_the_canons_key(ctx):
    panels = ctx.app.panel_registry

    assert panels.get("haybale-testing:panel:TestDeleteNodeMenuPanel") is DeleteNodePanel
    assert DeleteNodePanel in panels.get_panels(TestNodeMenu)
    assert isinstance(_NodeMenuHost(), TestNodeActions)


def test_the_node_verbs_protocol_asks_a_host_for_the_verbs_alone(request: pytest.FixtureRequest) -> None:
    assert not hasattr(_NodeMenuHost, "__test__")
    assert isinstance(_NodeMenuHost(), TestNodeActions)
    assert "__test__" not in TestNodeActions.__protocol_attrs__  # type: ignore[attr-defined]  # typing's runtime set, not in typeshed

    # pytest still skips the protocol, though its name starts with "Test" and a test module imports it.
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        collected = pytest.Class.from_parent(
            request.node.parent, name="TestNodeActions", obj=TestNodeActions
        ).collect()
    assert collected == []
    assert not [w for w in caught if issubclass(w.category, pytest.PytestCollectionWarning)]


async def test_clicking_the_row_deletes_the_selected_node_through_the_host(
    user: User, ctx: SessionContext, graph_with_library_system: BaseGraph
) -> None:
    node: Any = make_node(graph_with_library_system, _ADD)
    ctx.data[EditState].active_node = node
    host = _NodeMenuHost()
    applied, menu = await _node_menu(user, ctx, host)
    assert applied == [DeleteNodePanel]

    (row,) = [el for el in menu.box.descendants() if MENU_ROW_CLASS in el.classes]
    click(user, row)

    assert host.deleted == [node.node_id]


async def test_without_a_selected_node_the_panel_does_not_apply(user: User, ctx: SessionContext) -> None:
    applied, menu = await _node_menu(user, ctx, _NodeMenuHost())

    assert applied == []
    assert not [el for el in menu.box.descendants() if MENU_ROW_CLASS in el.classes]
