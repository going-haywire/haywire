"""TestDeleteNodeMenuPanel, the panel canon's example: shown for a selected node, it calls its host."""

from __future__ import annotations

import warnings
from collections.abc import AsyncGenerator
from typing import Any, cast
from unittest.mock import MagicMock

import pytest
from nicegui import ui
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from haybale_testing.panels.graph.menu.node.node import TestDeleteNodeMenuPanel as DeleteNodePanel
from haybale_testing.surfaces import TestNodeActions, TestNodeMenu
from haywire.core.session.context import SessionContext
from haywire.core.state import LibraryStateContainer, StateRegistry
from haywire.ui.panel.host_rendering import partition_panels, render_panel
from haywire.ui.panel.layout import PanelLayout
from tests.conftest import attach_stub_session

pytestmark = pytest.mark.unit


class _App:
    workspace_root = "/tmp"
    library_service = None

    def __init__(self) -> None:
        self.library_state_container = LibraryStateContainer(StateRegistry())


class _NodeMenuHost:
    """What a host of the node menu hands its panels: the verbs `TestNodeMenu.provides` names."""

    def __init__(self) -> None:
        self.deleted: list[str] = []

    def test_delete_node(self, node_id: str) -> None:
        self.deleted.append(node_id)

    def test_copy_node(self, node_id: str) -> None: ...
    def test_redraw_node(self, node_id: str) -> None: ...
    def test_revalidate_node(self, node_id: str) -> None: ...
    def test_reset_node(self, node_id: str) -> None: ...


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def user() -> AsyncGenerator[User, None]:
    async with user_simulation() as u:
        yield u


def _context(register_edit_state, node_id: str | None) -> SessionContext:
    app = _App()
    edit_state = register_edit_state(app.library_state_container, "s")
    ctx = attach_stub_session(SessionContext(session_id="s", app=cast(Any, app)))
    node = None if node_id is None else MagicMock(node_id=node_id)
    ctx.data[edit_state].active_node = node
    return ctx


def _draw_node_menu(ctx: SessionContext, host: _NodeMenuHost) -> list[type]:
    """Draw the node menu's panels as a host does, and return the ones that applied."""
    applies, _disabled = partition_panels([DeleteNodePanel], ctx)
    layout = PanelLayout(ui.column())
    for panel_cls in applies:
        render_panel(panel_cls, ctx, layout, actions_host=host)
    return applies


def test_the_panel_sits_on_the_node_menu_whose_host_provides_the_node_verbs() -> None:
    assert DeleteNodePanel.class_identity.surface is TestNodeMenu
    assert isinstance(_NodeMenuHost(), TestNodeActions)
    assert DeleteNodePanel.class_identity.registry_key == "haybale-testing:panel:TestDeleteNodeMenuPanel"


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


@pytest.mark.anyio
async def test_clicking_the_row_deletes_the_selected_node_through_the_host(
    user: User, register_edit_state
) -> None:
    ctx = _context(register_edit_state, "n1")
    host = _NodeMenuHost()

    @ui.page("/")
    def page() -> None:
        assert _draw_node_menu(ctx, host) == [DeleteNodePanel]

    await user.open("/")
    user.find(kind=ui.row).click()  # the menu row; its click handler sits on the row, not on its label

    assert host.deleted == ["n1"]


@pytest.mark.anyio
async def test_without_a_selected_node_the_panel_does_not_apply(user: User, register_edit_state) -> None:
    ctx = _context(register_edit_state, None)

    @ui.page("/")
    def page() -> None:
        assert _draw_node_menu(ctx, _NodeMenuHost()) == []

    await user.open("/")
    await user.should_not_see("Delete Node")
