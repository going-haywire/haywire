"""A real graph editor in a real session, for tests that go through the editor's seam (CS-V2, CS-V3).

What the studio does at startup and on "New graph", minus the window around it: a
``LibraryStateContainer`` of its own, its states enabled library by library
(``on_library_enabled``, as ``LibrarySystemService.initialize`` catches up), a session from a
``SessionManager``, a new graph from the real ``HaystackState``, and the ``GraphEditor`` drawn by
its ``EditorWrapper`` on a NiceGUI ``user`` page. Nothing in it is a double, so a test checks the
graph, the session state or what the page shows: never the calls one Haywire object made to
another.

The container is the test's own: the session library system's shared one enabled its states
before any workspace root existed, and a haystack shared across tests would leak graphs.

    async def test_x(studio_user, studio):
        opened = await open_graph_editor(studio_user, studio)
        opened.entry.editor.create_wrapper(registry_key, position=(10, 10))

The browser is the one thing outside the process: ``browser_sends`` delivers an event as the
canvas's Vue component does, and ``BrowserLog`` records what the server sends the canvas back.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from nicegui import ui
from nicegui.testing import User
from nicegui.testing.user_interaction import UserInteraction


class _Project:
    """The parts of the studio app a session reads, taken from the real library service.

    The same stand-in the browser harness uses (``tests/ui/harness/routes.py``), with a state
    container of its own.
    """

    def __init__(self, library_service: Any, root: Path, container: Any) -> None:
        self.workspace_root = str(root)
        self.library_service = library_service
        self.node_registry = library_service.get_node_registry()
        self.node_factory = library_service.get_node_factory()
        self.panel_registry = library_service.get_panel_registry()
        self.skin_factory = library_service.get_skin_factory()
        self.widget_factory = library_service.get_widget_factory()
        self.library_state_container = container

    def on_client_deleted(self, *args: Any, **kwargs: Any) -> None:
        """Nothing to tear down: the fixture removes the session."""


@dataclass
class Studio:
    """A session over the real library system, with its states enabled."""

    library_service: Any
    session: Any


@dataclass
class OpenGraph:
    """A graph open in a drawn graph editor."""

    entry: Any  # haybale_haystack.graph_entry.GraphEntry
    editor: Any  # haybale_graph_editor.editors.graph_editor.GraphEditor
    wrapper: Any  # haywire.ui.editor.wrapper.EditorWrapper
    session: Any  # the session the editor draws in; publish commands on it
    nodes: list[str] = field(default_factory=list)  # ids of the nodes added before the draw, in order


def studio_session(library_service: Any, root: Path) -> Iterator[Studio]:
    """Yield a :class:`Studio` rooted at *root*; disable its states and remove its session after."""
    from haywire.core.di.context import set_library_state_container, set_session_manager, set_workspace_root
    from haywire.core.session.session_manager import SessionManager
    from haywire.core.session.workspace.manager import WorkspaceManager
    from haywire.core.signals import SignalDispatcher
    from haywire.core.state import LibraryStateContainer
    from haywire.core.state.registry import StateRegistry

    # States read these ambiently in on_enable, as the studio's own startup sets them;
    # own_ambient_di restores the previous values after the test.
    set_workspace_root(root)
    dispatcher = SignalDispatcher()
    container = LibraryStateContainer(library_service.injector.get(StateRegistry))
    set_library_state_container(container)
    container.bind_dispatcher(dispatcher)
    libraries = library_service.get_library_registry()
    loaded = [lib for name in libraries.list_names() if (lib := libraries.get_library(name)) is not None]
    manager = SessionManager(dispatcher=dispatcher, container=container)
    set_session_manager(manager)
    for library in loaded:
        container.on_library_enabled(library)
    session = manager.create_session(
        app_state=_Project(library_service, root, container),
        workspace_manager=WorkspaceManager(project_path=root),
    )
    yield Studio(library_service=library_service, session=session)
    manager.cleanup_all()
    for library in reversed(loaded):
        container.on_library_disabled(library)


async def open_graph_editor(
    user: User, studio: Studio, *, drawn: bool = True, nodes: Sequence[str] = ()
) -> OpenGraph:
    """Create a graph in the haystack, as "New graph" does, and draw its editor on a page.

    ``nodes`` are registry keys of nodes in the graph before the editor draws, as in a graph
    opened from its file: their cards are on the canvas from the first draw. A node added later
    gets its card once the graph's validation has run.

    With ``drawn=False`` only the editor's tab is drawn, as for a tab in the bar that was never
    activated: the editor exists and its command handlers are live, but its body is not drawn.
    """
    from haybale_graph_editor.editors.graph_editor import GraphEditor
    from haybale_haystack.states.haystack_state import HaystackState
    from haywire.ui.editor.registry import EditorRegistry
    from haywire.ui.editor.wrapper import EditorWrapper

    entry = studio.session.context.app_data[HaystackState].create_new()
    node_ids = []
    for i, key in enumerate(nodes):
        added = entry.editor.create_wrapper(key, position=(10.0 + 200 * i, 10.0))
        assert added is not None, f"could not add {key}"
        node_ids.append(added.node_id)
    entry.editor.history_manager.clear()
    registry = studio.library_service.injector.get(EditorRegistry)
    wrapper = EditorWrapper(
        GraphEditor.class_identity.registry_key,
        GraphEditor,
        registry,
        studio.session,
        binding_id=entry.binding_id,
    )

    @ui.page("/")
    def _page() -> None:
        if not drawn:
            with ui.tabs(), ui.tab(entry.binding_id):
                wrapper.render_tab_into(orientation="horizontal")
            return
        with ui.element("div").classes("w-full h-screen") as panel:
            wrapper.draw(panel)

    await user.open("/")
    errors = wrapper.state.get_errors()
    assert not errors, f"the graph editor failed to draw: {errors}"
    return OpenGraph(
        entry=entry, editor=wrapper.instance, wrapper=wrapper, session=studio.session, nodes=node_ids
    )


def canvas_of(user: User) -> Any:
    """The one graph canvas on the page (``GraphCanvasVue``)."""
    from haywire.ui.components.graph.canvas import GraphCanvasVue

    assert user.client is not None
    (canvas,) = [el for el in user.client.elements.values() if isinstance(el, GraphCanvasVue)]
    return canvas


def browser_sends(user: User, event: Any) -> None:
    """Deliver ``event`` (a ``BaseGraphEvent``) from the browser, as the canvas's Vue component emits it."""
    UserInteraction(user, {canvas_of(user)}, None).trigger("canvasEvent", event.to_dict())


_SYNC_CALL = re.compile(r'return runMethod\((\d+), "handleSyncEvent", (.*)\)', re.S)


@dataclass
class BrowserLog:
    """The sync events the server sent the canvas in the browser, as the browser receives them.

    Each entry is the wire form of a ``BaseGraphEvent``: ``{"event_type": ..., "data": {...}}``.
    """

    events: list[dict[str, Any]] = field(default_factory=list)

    def of_type(self, event_type: str) -> list[dict[str, Any]]:
        """The ``data`` of each sent event of ``event_type``, in order."""
        return [e["data"] for e in self.events if e["event_type"] == event_type]


def record_browser(user: User) -> BrowserLog:
    """Record from now on the sync events the server sends the page's canvas.

    The browser is outside the process (CS-V3), so the record is taken where the server hands a
    call to it: the client's ``run_javascript``, which every ``run_method`` goes through.
    """
    client = user.client
    assert client is not None
    log = BrowserLog()
    send = client.run_javascript

    def run_javascript(code: str, *, timeout: float = 1.0) -> Any:
        if (match := _SYNC_CALL.fullmatch(code)) is not None:
            log.events.extend(json.loads(match.group(2)))
        return send(code, timeout=timeout)

    client.run_javascript = run_javascript  # type: ignore[method-assign]
    return log
