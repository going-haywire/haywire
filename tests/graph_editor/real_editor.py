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

A test's studio ends as the studio's does when a window goes, and its graphs go with it: the
session library system outlives the test, and a card, an editor or a graph's node left subscribed
to it would answer every later reload on the worker (#601). The ``studio_user`` fixtures delete
each page as NiceGUI deletes one its browser left (``discard_pages``); ``studio_session`` cleans
what the pages drew, as the shell does, removes the sessions, releases the haystack's graphs, and
disables the states, which stops the threads they started (#610).

    async def test_x(studio_user, studio):
        opened = await open_graph_editor(studio_user, studio)
        opened.entry.editor.create_wrapper(registry_key, position=(10, 10))

The browser is the one thing outside the process: ``browser_sends`` delivers an event as the
canvas's Vue component does, and ``BrowserLog`` records what the server sends the canvas back.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

from nicegui import Client, ui
from nicegui.testing import User
from nicegui.testing.user_interaction import UserInteraction


class _Project:
    """The parts of the studio app a session reads, taken from the real library service.

    The same stand-in the browser harness uses (``tests/ui/harness/routes.py``), with a state
    container of its own. ``workspace_manager`` holds the project's workspace layout, as
    ``HaywireApp.workspace_manager`` does: the first session's. A session made later reads the
    file afresh (``studio_session``).
    """

    def __init__(self, library_service: Any, root: Path, container: Any, workspace_manager: Any) -> None:
        self.workspace_root = str(root)
        self.workspace_manager = workspace_manager
        self.library_service = library_service
        self.node_registry = library_service.get_node_registry()
        self.node_factory = library_service.get_node_factory()
        self.panel_registry = library_service.get_panel_registry()
        self.skin_factory = library_service.get_skin_factory()
        self.widget_factory = library_service.get_widget_factory()
        self.library_state_container = container

    def on_client_deleted(self, *args: Any, **kwargs: Any) -> None:
        """Nothing to tear down: the fixture removes the session."""

    def save_workspace(self, shell: Any = None) -> None:
        """Save the workspace layout, as the top bar's *Save workspace layout* has the studio do.

        The studio's own ``HaywireApp.save_workspace``, which reads nothing of the app but its
        ``workspace_manager``: the shell's ``collect_snapshot`` merged into the layout last saved.
        """
        from haywire_studio.app import HaywireApp

        HaywireApp.save_workspace(cast(Any, self), shell)


@dataclass
class Studio:
    """A session over the real library system, with its states enabled."""

    library_service: Any
    session: Any
    new_session: Callable[[], Any]  # another session of the same studio, as a second window opens one
    manager: Any = None  # the SessionManager the sessions belong to
    dispatcher: Any = None  # the SignalDispatcher every session of the studio hears broadcasts on
    container: Any = None  # the studio's own LibraryStateContainer, its states enabled
    windows: list[Any] = field(default_factory=list)  # the slots and editors the pages drew, as a shell's


@dataclass
class OpenGraph:
    """A graph open in a drawn graph editor."""

    entry: Any  # haybale_haystack.graph_entry.GraphEntry
    editor: Any  # haybale_graph_editor.editors.graph_editor.GraphEditor
    wrapper: Any  # haywire.ui.editor.wrapper.EditorWrapper
    session: Any  # the session the editor draws in; publish commands on it
    nodes: list[str] = field(default_factory=list)  # ids of the nodes added before the draw, in order
    panel: Any = None  # the element the editor is drawn in (its tab, when not drawn)


def discard_pages() -> None:
    """Delete every page of the user simulation as NiceGUI deletes one its browser left.

    Each page's delete handlers run, as after ``reconnect_timeout``; NiceGUI's own reset drops
    them unrun. Call it before the simulation ends.
    """
    for client in list(Client.instances.values()):
        client.delete()


def studio_session(library_service: Any, root: Path) -> Iterator[Studio]:
    """Yield a :class:`Studio` rooted at *root*; after the test, end it as the studio ends a window.

    What the pages drew (``Studio.windows``) is cleaned up and the sessions are removed, in the
    order of ``HaywireApp.on_client_deleted``; then the states are disabled as a library's
    disable does it, a ``CLASS_REMOVED`` for each state class, which runs its ``on_disable``:
    the haystack's releases its graphs (#608). ``on_library_disabled`` alone only forgets the
    library, and a thread a state started would outlive the test (#610).
    """
    from haywire.core.di.context import set_library_state_container, set_session_manager, set_workspace_root
    from haywire.core.registry.lifecycle_event import LifeCycleEvent, LifeCycleEventType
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
    project = _Project(library_service, root, container, WorkspaceManager(project_path=root))

    def new_session() -> Any:
        return manager.create_session(
            app_state=project, workspace_manager=WorkspaceManager(project_path=root)
        )

    studio = Studio(
        library_service=library_service,
        session=manager.create_session(app_state=project, workspace_manager=project.workspace_manager),
        new_session=new_session,
        manager=manager,
        dispatcher=dispatcher,
        container=container,
    )
    yield studio
    for drawn in studio.windows:
        drawn.cleanup()
    manager.cleanup_all()
    states = library_service.injector.get(StateRegistry)
    for library in reversed(loaded):
        container.on_lifecycle_events(
            [
                LifeCycleEvent(key, LifeCycleEventType.CLASS_REMOVED, None, library.identity)
                for key in states.get_classes_for_library(library.identity)
            ]
        )
        container.on_library_disabled(library)


async def open_graph_editor(
    user: User,
    studio: Studio,
    *,
    drawn: bool = True,
    nodes: Sequence[str] = (),
    prepare: Callable[[Any], None] | None = None,
) -> OpenGraph:
    """Create a graph in the haystack, as "New graph" does, and draw its editor on a page.

    ``nodes`` are registry keys of nodes in the graph before the editor draws, as in a graph
    opened from its file: their cards are on the canvas from the first draw. A node added later
    gets its card once the graph's validation has run. ``prepare`` is called with the new
    entry after its nodes are added and before the draw, as for a graph whose file set a prop.

    With ``drawn=False`` only the editor's tab is drawn, as for a tab in the bar that was never
    activated: the editor exists and its command handlers are live, but its body is not drawn.
    """
    (opened,) = await _open_in_sessions(user, studio, [studio.session], nodes, prepare, drawn=drawn)
    return opened


async def open_in_two_sessions(user: User, studio: Studio, *, nodes: Sequence[str] = ()) -> list[OpenGraph]:
    """Open one graph in an editor of each of two sessions, side by side on one page.

    Two windows on one studio, as two users see one document: the graph is the same object,
    and everything else (the editor, its levels, the session's state) is each session's own.
    """
    return await _open_in_sessions(user, studio, [studio.session, studio.new_session()], nodes, None)


def _panel_of(user: User, wrapper: Any) -> Any:
    """The tab panel a slot draws ``wrapper``'s editor in."""
    assert user.client is not None
    (panel,) = [
        el
        for el in user.client.elements.values()
        if isinstance(el, ui.tab_panel) and el.props.get("data-hw-binding") == wrapper.editor_binding_id
    ]
    return panel


async def _open_in_sessions(
    user: User,
    studio: Studio,
    sessions: Sequence[Any],
    nodes: Sequence[str],
    prepare: Callable[[Any], None] | None,
    *,
    drawn: bool = True,
) -> list[OpenGraph]:
    entry, node_ids = _new_graph(studio, nodes, prepare)
    panes = [(session, entry, node_ids) for session in sessions]
    return await _draw_editors(user, studio, panes, drawn=drawn)


async def _draw_editors(
    user: User, studio: Studio, panes: Sequence[tuple[Any, Any, list[str]]], *, drawn: bool = True
) -> list[OpenGraph]:
    """Draw a graph editor per ``(session, entry, node ids)`` in ``panes``, side by side on one page."""
    from haybale_graph_editor.editors.graph_editor import GraphEditor
    from haywire.ui.editor.registry import EditorRegistry
    from haywire.ui.editor.wrapper import EditorWrapper

    registry = studio.library_service.injector.get(EditorRegistry)
    wrappers = [
        EditorWrapper(
            GraphEditor.class_identity.registry_key,
            GraphEditor,
            registry,
            session,
            binding_id=entry.binding_id,
        )
        for session, entry, _ids in panes
    ]
    studio.windows.extend(wrappers)
    drawn_in: list[Any] = []

    @ui.page("/")
    def _page() -> None:
        drawn_in.clear()
        for wrapper, (_session, entry, _ids) in zip(wrappers, panes, strict=True):
            if not drawn:
                with ui.tabs(), ui.tab(entry.binding_id) as tab:
                    wrapper.render_tab_into(orientation="horizontal")
                drawn_in.append(tab)
                continue
            wrapper.on_focus()  # a slot activates a wrapper before it draws it
            with ui.element("div").classes("w-full h-screen") as panel:
                wrapper.draw(panel)
            drawn_in.append(panel)

    await user.open("/")
    opened = []
    for wrapper, (session, entry, node_ids), panel in zip(wrappers, panes, drawn_in, strict=True):
        errors = wrapper.state.get_errors()
        assert not errors, f"the graph editor failed to draw: {errors}"
        opened.append(
            OpenGraph(
                entry=entry,
                editor=wrapper.instance,
                wrapper=wrapper,
                session=session,
                nodes=node_ids,
                panel=panel,
            )
        )
    return opened


def _new_graph(
    studio: Studio, nodes: Sequence[str], prepare: Callable[[Any], None] | None
) -> tuple[Any, list[str]]:
    """A new haystack graph holding ``nodes``, with an empty history; ``prepare`` is called with it."""
    from haybale_haystack.states.haystack_state import HaystackState

    entry = studio.session.context.app_data[HaystackState].create_new()
    node_ids = []
    for i, key in enumerate(nodes):
        added = entry.editor.create_wrapper(key, position=(10.0 + 200 * i, 10.0))
        assert added is not None, f"could not add {key}"
        node_ids.append(added.node_id)
    entry.editor.history_manager.clear()
    if prepare is not None:
        prepare(entry)
    return entry, node_ids


@dataclass
class GraphTabs:
    """Graphs open as tabs of one slot, as the studio's edit area holds them; the first is shown."""

    graphs: list[OpenGraph]

    def focus(self, user: User, opened: OpenGraph) -> None:
        """Click ``opened``'s tab in the slot's bar."""
        UserInteraction(user, {self._tab(user, opened)}, None).click()

    def close(self, user: User, opened: OpenGraph) -> None:
        """Click the close button on ``opened``'s tab; the slot closes it once the editor agrees."""
        (button,) = [el for el in self._tab(user, opened).descendants() if isinstance(el, ui.button)]
        UserInteraction(user, {button}, None).click()

    def is_open(self, user: User, opened: OpenGraph) -> bool:
        """Whether ``opened``'s tab is still in the slot's bar."""
        return self._tab(user, opened) is not None

    def label(self, user: User, opened: OpenGraph) -> str:
        """The name ``opened``'s tab shows in the slot's bar."""
        return _label_of(self._tab(user, opened))

    @staticmethod
    def _tab(user: User, opened: OpenGraph) -> Any:
        assert user.client is not None
        testid = f"{_SLOT_TAB}{opened.wrapper.editor_binding_id}"
        return next(
            (el for el in user.client.elements.values() if el.props.get("data-testid") == testid),
            None,
        )


async def open_graph_tabs(user: User, studio: Studio, documents: Sequence[Sequence[str]]) -> GraphTabs:
    """Open one graph per item of ``documents`` as a tab of a real edit slot; the first tab is shown.

    Each item is the ``nodes`` of :func:`open_graph_editor`. A tab not shown has no editor yet
    (``OpenGraph.editor`` is ``None``): the slot makes and draws it the first time it is shown.
    """
    from haywire.ui.editor.identity import SlotName

    (tabs,) = await _open_slots(user, studio, [(SlotName.EDIT, documents)])
    return tabs


async def open_side_by_side(
    user: User, studio: Studio, left: Sequence[Sequence[str]], right: Sequence[Sequence[str]]
) -> tuple[GraphTabs, GraphTabs]:
    """Open two panes side by side in one session: ``left`` in the edit area, ``right`` in the aside.

    Each pane is a real slot holding its graphs as tabs, the first shown, as in
    :func:`open_graph_tabs`. The right pane is drawn last, so it holds the session.
    """
    from haywire.ui.editor.identity import SlotName

    left_tabs, right_tabs = await _open_slots(user, studio, [(SlotName.EDIT, left), (SlotName.ASIDE, right)])
    return left_tabs, right_tabs


async def _open_slots(
    user: User, studio: Studio, panes: Sequence[tuple[Any, Sequence[Sequence[str]]]]
) -> list[GraphTabs]:
    """Draw a real ``TabSlot`` per ``(slot name, documents)`` in ``panes``, side by side on one page."""
    from haybale_graph_editor.editors.graph_editor import GraphEditor
    from haywire.ui.app.tab_slot import TabSlot
    from haywire.ui.editor.registry import EditorRegistry

    made = [[_new_graph(studio, nodes, None) for nodes in documents] for _name, documents in panes]
    registry = studio.library_service.injector.get(EditorRegistry)
    wrappers: list[list[Any]] = [[] for _ in panes]

    @ui.page("/")
    def _page() -> None:
        with ui.row().classes("w-full h-screen no-wrap gap-0"):
            for (name, _documents), entries, mine in zip(panes, made, wrappers, strict=True):
                mine.clear()
                slot = TabSlot(studio.session, name, registry)
                studio.windows.append(slot)
                for i, (entry, _ids) in enumerate(entries):
                    wrapper = slot.add_binding(
                        GraphEditor.class_identity.registry_key,
                        GraphEditor,
                        entry.binding_id,
                        activate=i == 0,
                    )
                    assert wrapper is not None
                    mine.append(wrapper)
                with ui.element("div").classes("h-full flex-1") as area:
                    slot.render(area)

    await user.open("/")
    return [
        GraphTabs(
            graphs=[
                OpenGraph(
                    entry=entry,
                    editor=wrapper.instance,
                    wrapper=wrapper,
                    session=studio.session,
                    nodes=ids,
                    panel=_panel_of(user, wrapper),
                )
                for (entry, ids), wrapper in zip(entries, mine, strict=True)
            ]
        )
        for entries, mine in zip(made, wrappers, strict=True)
    ]


@dataclass
class Inspector:
    """An editor of the session's context slot (the Properties editor), drawn beside a graph editor."""

    panel: Any  # the element it is drawn in

    async def show(self, user: User, icon: str) -> None:
        """Click the tab of the editor's toolbar that shows ``icon`` (a surface's ``presentation.icon``).

        The toolbar redraws after a selection on the event loop's next turn, and a greyed tab takes
        no click, so the click waits for the tab to be live.
        """
        from tests.ui.user_wait import eventually

        def live() -> Any:
            return next(
                (
                    el
                    for el in self.panel.descendants()
                    if isinstance(el, ui.button)
                    and el.props.get("icon") == icon
                    and el.style.get("pointer-events") != "none"
                ),
                None,
            )

        assert await eventually(lambda: live() is not None), f"the {icon} tab is live"
        UserInteraction(user, {live()}, None).click()

    def section(self, panel_cls: Any) -> Any:
        """The section ``panel_cls`` is drawn in on the tab shown, or ``None``."""
        testid = f"panel:{panel_cls.class_identity.registry_key}"
        return next((el for el in self.panel.descendants() if el.props.get("data-testid") == testid), None)


async def open_with_inspector(
    user: User,
    studio: Studio,
    *,
    nodes: Sequence[str] = (),
    prepare: Callable[[Any], None] | None = None,
    beside: Any = None,
) -> tuple[OpenGraph, Inspector]:
    """Open a graph as :func:`open_graph_editor` does, with the session's Properties editor beside it.

    The Properties editor is a real one, in a real context slot of the same session: it shows
    what the session has selected, and redraws as the studio's does. ``beside`` names another
    editor of the context slot to draw there instead (``HistoryEditor``).
    """
    from haybale_graph_editor.editors.graph_editor import GraphEditor
    from haybale_studio.editors.properties_editor import PropertiesEditor
    from haywire.ui.app.tab_slot import TabSlot
    from haywire.ui.editor.identity import SlotName
    from haywire.ui.editor.registry import EditorRegistry
    from haywire.ui.editor.wrapper import EditorWrapper

    entry, node_ids = _new_graph(studio, nodes, prepare)
    registry = studio.library_service.injector.get(EditorRegistry)
    wrapper = EditorWrapper(
        GraphEditor.class_identity.registry_key,
        GraphEditor,
        registry,
        studio.session,
        binding_id=entry.binding_id,
    )
    studio.windows.append(wrapper)
    drawn_in: dict[str, Any] = {}

    @ui.page("/")
    def _page() -> None:
        with ui.row().classes("w-full h-screen no-wrap gap-0"):
            wrapper.on_focus()  # a slot activates a wrapper before it draws it
            with ui.element("div").classes("h-full flex-1") as panel:
                wrapper.draw(panel)
            slot = TabSlot(studio.session, SlotName.CONTEXT, registry)
            studio.windows.append(slot)
            editor_cls: Any = beside or PropertiesEditor
            added = slot.add_binding(editor_cls.class_identity.registry_key, editor_cls, activate=True)
            assert added is not None
            with ui.element("div").classes("h-full w-96") as aside:
                slot.render(aside)
        drawn_in.update(graph=panel, inspector=aside)

    await user.open("/")
    errors = wrapper.state.get_errors()
    assert not errors, f"the graph editor failed to draw: {errors}"
    opened = OpenGraph(
        entry=entry,
        editor=wrapper.instance,
        wrapper=wrapper,
        session=studio.session,
        nodes=node_ids,
        panel=drawn_in["graph"],
    )
    return opened, Inspector(panel=drawn_in["inspector"])


def _shown(element: Any) -> bool:
    """Whether ``element`` is on screen: visible, and in the shown panel of every tab panels above it."""
    while element is not None:
        if not element.visible:
            return False
        parent = element.parent_slot.parent if element.parent_slot is not None else None
        if isinstance(element, ui.tab_panel) and isinstance(parent, ui.tab_panels):
            if parent.value != element.props.get("name"):
                return False
        element = parent
    return True


def _within(user: User, kind: type, opened: OpenGraph | None) -> list[Any]:
    """The elements of ``kind`` on the page, oldest first; only those in ``opened``'s editor if given."""
    assert user.client is not None
    found = [el for el in user.client.elements.values() if isinstance(el, kind)]
    if opened is None:
        return found
    inside = {id(el) for el in opened.panel.descendants()}
    return [el for el in found if id(el) in inside]


def canvas_of(user: User, opened: OpenGraph | None = None) -> Any:
    """The graph canvas on screen (``GraphCanvasVue``), or ``opened``'s when the page shows several.

    A tab, level or view not on screen keeps its canvas, which the browser does not show.
    """
    from haywire.ui.components.graph.canvas import GraphCanvasVue

    (canvas,) = [el for el in _within(user, GraphCanvasVue, opened) if _shown(el)]
    return canvas


def canvases_of(user: User, opened: OpenGraph | None = None) -> list[Any]:
    """Every graph canvas on the page, or in ``opened``'s editor, on screen or not, oldest first."""
    from haywire.ui.components.graph.canvas import GraphCanvasVue

    return _within(user, GraphCanvasVue, opened)


def browser_sends(user: User, event: Any, opened: OpenGraph | None = None) -> None:
    """Deliver ``event`` (a ``BaseGraphEvent``) from the browser, as the canvas on screen emits it."""
    UserInteraction(user, {canvas_of(user, opened)}, None).trigger("canvasEvent", event.to_dict())


@dataclass
class LevelBar:
    """The level bar of a graph editor as the user sees it: one tab per open level."""

    tabs: list[str]  # each tab's label, in order; empty while only the document is open
    shown: str | None  # the label of the tab on screen
    _elements: dict[str, Any] = field(default_factory=dict, repr=False)

    def click(self, user: User, label: str) -> None:
        """Click the tab labelled ``label``."""
        UserInteraction(user, {self._elements[label]}, None).click()

    def close(self, user: User, label: str) -> None:
        """Click the close button on the tab labelled ``label``."""
        (button,) = [el for el in self._elements[label].descendants() if isinstance(el, ui.button)]
        UserInteraction(user, {button}, None).click()

    def can_close(self, label: str) -> bool:
        """Whether the tab labelled ``label`` has a close button."""
        return any(isinstance(el, ui.button) for el in self._elements[label].descendants())


def _label_of(element: Any) -> str:
    (label,) = [el for el in element.descendants() if isinstance(el, ui.label)]
    return label.text


_SLOT_TAB = "slot-tab:"  # the test id a slot gives each tab of its bar (``Slot._stamp_bar_item``)


def _is_slot_bar(tabs: Any) -> bool:
    return any(str(el.props.get("data-testid", "")).startswith(_SLOT_TAB) for el in tabs.descendants())


def level_bar(user: User, opened: OpenGraph | None = None) -> LevelBar:
    """Read the level bar of the editor on screen, or of ``opened``'s."""
    bars = [el for el in _within(user, ui.tabs, opened) if _shown(el) and not _is_slot_bar(el)]
    if not bars:
        return LevelBar(tabs=[], shown=None)
    (bar,) = bars
    tabs = [el for el in bar.descendants() if isinstance(el, ui.tab)]
    elements = {_label_of(tab): tab for tab in tabs}
    shown = next((_label_of(tab) for tab in tabs if tab.props.get("name") == bar.value), None)
    return LevelBar(tabs=list(elements), shown=shown, _elements=elements)


@dataclass
class Breadcrumb:
    """The breadcrumb in a graph editor's header: where the level on screen sits in the tree."""

    crumbs: list[str]  # each crumb's label, from the document down; empty while the document is on screen
    _elements: dict[str, Any] = field(default_factory=dict, repr=False)

    def click(self, user: User, label: str) -> None:
        """Click the crumb labelled ``label``."""
        UserInteraction(user, {self._elements[label]}, None).click()


def breadcrumb(user: User, opened: OpenGraph | None = None) -> Breadcrumb:
    """Read the breadcrumb of the editor on screen, or of ``opened``'s.

    The crumbs are the labels of the row the chevrons between them sit in.
    """
    chevrons = [
        el for el in _within(user, ui.icon, opened) if el.props.get("name") == "chevron_right" and _shown(el)
    ]
    if not chevrons:
        return Breadcrumb(crumbs=[])
    row = chevrons[0].parent_slot.parent
    labels = [el for el in row.descendants() if isinstance(el, ui.label)]
    return Breadcrumb(crumbs=[el.text for el in labels], _elements={el.text: el for el in labels})


_METHOD_CALL = re.compile(r'return runMethod\((\d+), "(\w+)", (.*)\)', re.S)


@dataclass
class BrowserLog:
    """The sync events the server sent the canvas in the browser, as the browser receives them.

    Each entry is the wire form of a ``BaseGraphEvent``: ``{"event_type": ..., "data": {...}}``.
    """

    events: list[dict[str, Any]] = field(default_factory=list)
    calls: list[tuple[int, str, list[Any]]] = field(default_factory=list)  # (element id, method, args)

    def of_type(self, event_type: str) -> list[dict[str, Any]]:
        """The ``data`` of each sent event of ``event_type``, in order."""
        return [e["data"] for e in self.events if e["event_type"] == event_type]

    def methods_run_on(self, element: Any) -> list[tuple[str, list[Any]]]:
        """Each method the server ran on ``element`` in the browser, with its arguments, in order."""
        return [(name, args) for el, name, args in self.calls if el == element.id]


def record_browser(user: User) -> BrowserLog:
    """Record from now on each element method the server runs in the browser, the canvas's sync events too.

    The browser is outside the process (CS-V3), so the record is taken where the server hands a
    call to it: the client's ``run_javascript``, which every ``run_method`` goes through.
    """
    client = user.client
    assert client is not None
    log = BrowserLog()
    send = client.run_javascript

    def run_javascript(code: str, *, timeout: float = 1.0) -> Any:
        if (match := _METHOD_CALL.fullmatch(code)) is not None:
            element, method, args = int(match.group(1)), match.group(2), json.loads(match.group(3))
            log.calls.append((element, method, args))
            if method == "handleSyncEvent":
                log.events.extend(args)
        return send(code, timeout=timeout)

    client.run_javascript = run_javascript  # type: ignore[method-assign]
    return log
