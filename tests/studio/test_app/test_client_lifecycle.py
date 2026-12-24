"""A window's session ends when NiceGUI deletes its page, and every other window hears of it.

NiceGUI deletes a page when its tab is closed or reloaded and the browser does not reconnect
within ``reconnect_timeout``; a websocket drop the page reconnects from is not a deletion. The
studio's app then cleans up the page's shell and removes its session.

The page is the studio's own (``HaywireApp.create_ui``), opened in NiceGUI's user simulation, and
the deletion is NiceGUI's (``Client.delete``), as after a browser left. The app is built with
``__new__``: its constructor boots a second library system with every installed library and
starts their file watchers, which nothing stops. In its place, the app is given what its
constructor would set: the session library system, and the session manager and dispatcher of a
real studio (``tests/graph_editor/real_editor.py``).
"""

from __future__ import annotations

import gc
import logging
import sys
from collections.abc import AsyncIterator
from typing import Any

import pytest
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from haywire.core.session.workspace.manager import WorkspaceManager
from haywire.core.signals import PresenceChanged
from tests.graph_editor.real_editor import release_graphs
from tests.studio.test_app import studio_main

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


@pytest.fixture
async def window(studio, tmp_path) -> AsyncIterator[tuple[User, Any]]:
    """``(user, app)``: the studio's app, started by NiceGUI, and the user simulation that opens its page.

    The app registers its lifecycle handlers before NiceGUI starts (``studio_main.py``); NiceGUI
    runs its startup handlers, and its shutdown handler when the simulation ends.
    """
    from haywire_studio.app import HaywireApp
    from haywire_studio.error_hooks import ErrorHooks

    built: list[Any] = []

    def build() -> None:
        app = HaywireApp.__new__(HaywireApp)
        app.workspace_root = str(tmp_path)
        app._is_shutting_down = False
        app._shells = {}
        app._client_to_session = {}
        app._error_ledger_listener = app._activity_tracker_listener = None
        app._volume_store = app._volume_store_listener = None
        app._error_hooks = ErrorHooks(app._session_of_client)
        library = studio.library_service
        app.library_service = library
        app.node_registry = library.get_node_registry()
        app.node_factory = library.get_node_factory()
        app.panel_registry = library.get_panel_registry()
        app.skin_factory = library.get_skin_factory()
        app.widget_factory = library.get_widget_factory()
        app.library_state_container = studio.container
        app.session_manager = studio.manager
        app.signal_dispatcher = studio.dispatcher
        app.workspace_manager = WorkspaceManager(project_path=tmp_path)
        app._register_lifecycle()  # the constructor's last step
        app.create_ui()
        built.append(app)

    # Ending, the simulation drops from sys.modules the module of each page outside ``tests.``,
    # here the app's: a later import would load a second copy, which a patch of the first misses.
    kept = {name: sys.modules[name] for name in ("haywire_studio", "haywire_studio.app")}
    try:
        async with user_simulation(main_file=studio_main.main_file(build)) as user:
            yield user, built[0]
            # Before the simulation ends: the app's shutdown then disables the studio's states (#615),
            # and the haystack would drop its graphs with their nodes still subscribed (#608).
            release_graphs(studio.container)
    finally:
        sys.modules.update(kept)


async def _open_window(user: Any, studio: Any) -> Any:
    """Open the studio's page; return the session it made for the window."""
    before = set(studio.manager.active_sessions)
    await user.open("/")
    (session_id,) = set(studio.manager.active_sessions) - before
    return studio.manager.get_session(session_id)


async def test_deleting_a_page_removes_its_session(studio, window):
    user, _app = window
    opened = await _open_window(user, studio)

    user.client.delete()

    assert studio.manager.get_session(opened.session_id) is None
    assert studio.manager.get_session(studio.session.session_id) is studio.session


async def test_every_other_window_hears_that_a_page_was_deleted(studio, window):
    """Presence: each window's top bar lists who is connected."""
    user, _app = window
    await _open_window(user, studio)
    heard: list[Any] = []
    studio.session.subscribe(PresenceChanged, heard.append)

    user.client.delete()

    assert len(heard) == 1


async def test_a_closed_windows_shell_is_released(studio, window):
    """A shell left subscribed to the studio's registries would answer a hot reload for a window long gone.

    Nothing outside the page holds a cleaned-up shell, so once the page is deleted, it can be collected.
    """
    from haywire.ui.app.shell import AppShell

    user, _app = window
    opened = await _open_window(user, studio)

    def shells() -> list[AppShell]:
        gc.collect()
        return [o for o in gc.get_objects() if isinstance(o, AppShell) and o.session is opened]

    assert len(shells()) == 1
    user.client.delete()

    assert shells() == []


async def test_a_page_with_no_session_is_deleted_without_touching_any(studio, window, caplog):
    """A page of the app that is not the studio's window, or one whose handshake failed."""
    from nicegui import ui

    @ui.page("/other")
    def _other() -> None:
        ui.label("not the studio")

    user, _app = window
    await user.open("/other")
    sessions = studio.manager.active_sessions
    heard: list[Any] = []
    studio.session.subscribe(PresenceChanged, heard.append)

    user.client.delete()

    assert studio.manager.active_sessions == sessions
    assert heard == []
    assert not [r for r in caplog.records if r.levelno >= logging.ERROR and r.name.startswith("nicegui")]


async def test_a_websocket_drop_the_page_reconnects_from_keeps_its_session(studio, window):
    """A dropped connection is not a closed window: a laptop lid closed for a moment keeps its work.

    The drop and the reconnect are delivered as NiceGUI's socket transport delivers them.
    """
    user, _app = window
    opened = await _open_window(user, studio)
    client = user.client
    await client.handle_handshake("socket-1", "tab", None, "document", None)

    client.handle_disconnect("socket-1")
    assert studio.manager.get_session(opened.session_id) is opened
    await client.handle_handshake("socket-2", "tab", None, "document", None)

    assert studio.manager.get_session(opened.session_id) is opened


async def test_a_closed_windows_graph_cards_are_released(studio, haystack, window):
    """A card left subscribed to the skin factory redraws on each reload of its skin, for a window long gone.

    The graph is the haystack's and outlives the window; its cards are the window's. The factory's
    subscription is a strong reference, so a card it still held could not be collected (#601).
    """
    from haybale_graph_editor.editors.graph_canvas.ui_node import UINode
    from haybale_graph_editor.editors.graph_editor import GraphEditor
    from haywire.core.signals import Reveal
    from tests.haystack.real_haystack import ADD
    from tests.ui.user_wait import eventually

    user, _app = window
    entry = haystack.create_new()
    added = entry.editor.create_wrapper(ADD, position=(10.0, 10.0))
    assert added is not None
    opened = await _open_window(user, studio)
    opened.publish(Reveal(editor=GraphEditor, binding_id=entry.binding_id))

    def cards() -> list[UINode]:
        gc.collect()
        return [o for o in gc.get_objects() if isinstance(o, UINode) and o.wrapper.node_id == added.node_id]

    assert await eventually(lambda: len(cards()) == 1), "the window's editor has drawn the card"
    user.client.delete()

    assert cards() == []
    assert entry.graph.get_node_wrapper(added.node_id) is not None, "the graph outlives the window"
