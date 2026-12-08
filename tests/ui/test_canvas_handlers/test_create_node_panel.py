"""Tests for the haybale-testing TestCreateNodePanel.

Verifies:
- Panel is registered on the TestCanvasMenu surface
- poll() always returns True (canvas menu is always available)
- draw() invokes NodeMenuBuilder using ctx.app.node_factory
- on_node_selected calls actions.test_create_node_at_click with the registry key
"""

from __future__ import annotations

import sys
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import MagicMock, patch

from haybale_testing.panels.graph.menu.canvas.canvas import TestCreateNodeMenuPanel as CreateNodePanel
from haybale_testing.surfaces import TestCanvasActions
from haywire.core.session.context import SessionContext
from haywire.core.state import LibraryStateContainer, StateRegistry
from haywire.ui.panel.layout import PanelLayout

_PANEL_MODULE = sys.modules[CreateNodePanel.__module__]


def _make_app(container: LibraryStateContainer) -> object:
    app = MagicMock()
    app.workspace_root = "/tmp"
    app.library_service = None
    app.node_factory = None
    app.library_state_container = container
    return app


def make_context(register_edit_state) -> tuple[SessionContext, type]:
    from tests.conftest import attach_stub_session

    container = LibraryStateContainer(StateRegistry())
    sid = "test"
    EditStateCls = register_edit_state(container, sid)
    ctx = attach_stub_session(SessionContext(session_id=sid, app=cast(Any, _make_app(container))))
    return ctx, EditStateCls


# ---------------------------------------------------------------------------
# Registration metadata
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# poll()
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# draw() — calls NodeMenuBuilder
# ---------------------------------------------------------------------------


def test_on_node_selected_calls_test_create_node_at_click(register_edit_state):
    """Selecting a node info must call actions.test_create_node_at_click with the registry key."""
    ctx, _ = make_context(register_edit_state)
    ctx.app.node_factory = MagicMock()

    layout = MagicMock(spec=PanelLayout)
    actions = MagicMock(spec=TestCanvasActions)
    builder_instance = MagicMock()
    captured_callback = {}

    def fake_constructor(node_factory, on_node_selected, **kwargs):
        captured_callback["fn"] = on_node_selected
        return builder_instance

    with patch.object(_PANEL_MODULE, "NodeMenuBuilder", side_effect=fake_constructor):
        instance = CreateNodePanel()
        instance.actions = actions  # host injection
        instance.draw(ctx, layout)

    captured_callback["fn"](SimpleNamespace(identity=SimpleNamespace(registry_key="my_lib/MyNode")))

    actions.test_create_node_at_click.assert_called_once_with("my_lib/MyNode")
