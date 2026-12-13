# barn/haybale-haystack/haybale_haystack/editors/haystack_editor.py
from __future__ import annotations

import logging
from pathlib import Path

from nicegui import ui

from haybale_graph_editor.editors.graph_editor import GraphEditor, definition_path
from haybale_graph_editor.editors.graph_save_as import open_graph_save_as_dialog
from haybale_graph_editor.notices import GraphNotice, GraphNoticesChanged
from haybale_graph_editor.states.edit_state import EditState
from haybale_graph_editor.states.graph_app_state import GraphAppState
from haybale_haystack.editors.save_as_example import open_save_as_example_dialog, show_travel_problems
from haybale_haystack.flow_meter import FlowMeterView
from haybale_haystack.graph_entry import EntryKind, GraphEntry
from haybale_haystack.signals import HaystackReloaded, HaystackTeardown
from haybale_haystack.states.haystack_state import HaystackState
from haywire.api import (
    MacroRegistry,
    VolumeError,
    VolumePath,
    list_volumes,
    resolve_volume_path,
    volume_path_of,
)
from haywire.api.workbench import (
    AccessTier,
    ActiveGraphMoved,
    BaseEditor,
    BroadcastClose,
    Close,
    GraphDataMutated,
    GraphUnsavedChanged,
    LevelMode,
    Reveal,
    RevealGraphInstance,
    Save,
    SessionContext,
    SlotName,
    confirm_modal,
    editor,
    example_targets,
    hui,
    react_on,
    redraw_on,
)
from haywire.core.di.config import get_library_system
from haywire.core.execution.flow_metrics import FlowMeterSampler
from haywire.core.session import IAppState
from haywire.core.workspace import default_save_dir
from haywire.ui.components.popup import Popup
from haywire.ui.modals import pick_modal, rename_modal

logger = logging.getLogger(__name__)


def _in_a_volume(path: Path) -> bool:
    """Whether a volume's folder holds *path*, so a haystack stores it as a volume path."""
    target = path.resolve()
    return any(
        status.location is not None and target.is_relative_to(status.location.resolve())
        for status in list_volumes()
    )


#: Seconds between samples of the running graphs for the flow meters.
METER_INTERVAL_S = 0.5


def _refused(context: SessionContext, required: AccessTier, action: str) -> bool:
    """Return whether the principal lacks ``required``, telling them ``"<action> needs <tier> access"``."""
    if context.can_access(required):
        return False
    ui.notify(f"{action} needs {required.value} access", type="warning", position="top-right")
    return True


@editor(
    label="Haystack",
    icon=hui.icon.haystack,
    default_slot=SlotName.ACTION,
    description='All open graphs. Click to switch; "+" to create a new graph.',
    order=20,
    requires=AccessTier.VIEW,
)
class HaystackEditor(BaseEditor):
    """Left-area editor that lists all graphs tracked by Haystack.

    One entry per open file or new unnamed graph.  Clicking an entry fires
    EDITOR_FOCUSED with reveal_editor=GraphEditor and reveal_payload=entry.binding_id.
    The shell reveals the matching tab, then GraphEditor.on_focus updates
    context.data[EditState].active_graph / active_graph_path and emits ``ActiveGraphMoved``.

    - Click a row to make that graph active in the GraphEditor
    - Click the "+" button in the header to create a new unnamed graph
    - Save / load haystacks (named graph selections) via the header
    - Start / stop per-graph execution via play/stop buttons on each row
    - Save / Save-As / Rename / Delete graphs via per-row overflow menu

    """

    def __init__(self, wrapper):
        super().__init__(wrapper)
        self._list_container = None
        self._dismissed_notices: set[tuple[str, str]] = set()
        self._notice_popups: list[Popup] = []
        self._meters: dict[str, FlowMeterView] = {}
        self._samplers: dict[str, FlowMeterSampler] = {}
        self._meter_timer: ui.timer | None = None

    # ------------------------------------------------------------------
    # Signal-bus subscriptions / draw
    # ------------------------------------------------------------------

    @redraw_on(
        ActiveGraphMoved, GraphDataMutated, GraphUnsavedChanged, HaystackReloaded, GraphNoticesChanged
    )
    def _refresh_on_state_move(self, context: SessionContext, event) -> None:
        """Empty body: the decorator redraws after this returns.

        The decorator triggers ``wrapper.redraw()`` after
        this returns, which re-runs ``draw`` and ``_render_list``.
        """

    @react_on(HaystackTeardown)
    def _close_stale_tabs_on_teardown(self, context: SessionContext, event: HaystackTeardown) -> None:
        """Side-effect hook — fires regardless of active state.

        HaystackTeardown must run regardless of focus: when the
        haystack is hot-reloaded while this editor is backgrounded,
        the GraphEditor tabs in this session still need to be closed.
        Routes to ``_on_haystack_teardown`` which issues per-binding
        ``Close`` lifecycle commands.
        """
        self._on_haystack_teardown(context, event)

    @react_on(Save)
    def _on_save(self, context: SessionContext, event: Save) -> None:
        """Save the loaded haystack in place, or ask for a name when none is loaded."""
        self._on_save_haystack_in_place(context)

    @react_on(RevealGraphInstance)
    def _on_reveal_graph_instance_reopen(self, context: SessionContext, event: RevealGraphInstance) -> None:
        """Bring forward the tab of the document holding ``event.graph_id``, opening it if needed.

        The graph may be the document's own or a Group or macro placement interior
        in it, open or not. A tab this opens carries out the reveal when it draws
        (``EditState.pending_reveal``); a tab already open carries it out itself.
        """
        graph_app_state = context.app_data[GraphAppState]
        for container in graph_app_state.all_containers():
            graph = container.editor.graph
            if graph.graph_id != event.graph_id and definition_path(graph, event.graph_id) is None:
                continue
            edit_state = context.data[EditState]
            edit_state.pending_reveal = event
            try:
                context.session.publish(
                    Reveal(editor=GraphEditor, binding_id=container.binding_id, label=container.display_name)
                )
            finally:
                # A tab already open draws nothing, so the reveal must not wait for a later draw.
                edit_state.pending_reveal = None
            return

    def _on_haystack_teardown(self, context: SessionContext, signal: HaystackTeardown) -> None:
        """Translate the teardown fact into local tab-close lifecycle commands.

        Each session's HaystackEditor receives the cross-session
        HaystackTeardown signal and issues a local ``Close(binding_id=eid)``
        for every vanishing binding_id. AppShell fans the close across this
        session's TabSlots; sessions with no matching tab are unaffected.
        Local (not BroadcastClose) because the signal already broadcast
        and each session is reacting in parallel — broadcasting again
        would loop.
        """
        session = context.session
        if session is None:
            return
        for eid in signal.entry_ids:
            if not eid:
                continue
            try:
                session.publish(Close(binding_id=eid))
            except Exception as exc:
                logger.warning(f"HaystackEditor: Close({eid}) failed during teardown: {exc}")

    # No on_focus override needed: @redraw_on fires regardless of active-tab
    # state, so backgrounded HaystackEditor instances stay current with
    # ActiveGraphMoved / GraphDataMutated / GraphUnsavedChanged / HaystackReloaded.

    def draw(self, context: SessionContext, container: ui.element) -> None:
        with container:
            with ui.column().classes("w-full h-full gap-0"):
                self._render_header(context)
                with ui.scroll_area().classes("flex-1 w-full"):
                    self._list_container = ui.column().classes("w-full gap-0 p-1")
                    self._meter_timer = ui.timer(
                        METER_INTERVAL_S, lambda: self._sample_meters(context), active=False
                    )
                    self._render_list(context)

    # ------------------------------------------------------------------
    # header
    # ------------------------------------------------------------------

    def _render_header(self, context: SessionContext) -> None:
        """Draw the title, unsaved dot and haystack actions; the actions are drawn only for edit."""
        title = self._get_active_haystack_name(context) or "Haystacks"
        hs = context.app_data[HaystackState]
        is_dirty = hs.is_haystack_dirty
        # The dirty dot (when is_dirty=True) is rendered by slot_header
        # itself between the icon and the title — we only add the save
        # icon and the overflow menu on the action side here.
        with hui.slot_header(title, icon=hui.icon.haystack, is_dirty=is_dirty):
            if not context.can_edit():
                return
            # Save icon — paired with the dirty dot; only when dirty.
            if is_dirty:
                hui.icon_action(
                    hui.icon.save,
                    tooltip="Save",
                    on_click=lambda: self._on_save_haystack_in_place(context),
                )

            with ui.button(icon="more_vert").props("flat round dense size=sm").classes("flex-shrink-0"):
                with ui.menu():
                    ui.menu_item(
                        "Save As…",
                        on_click=lambda: self._on_save_haystack(context),
                    )
                    ui.menu_item(
                        "Load…",
                        on_click=lambda: self._on_load_haystack(context),
                    )
                    rename_item = ui.menu_item(
                        "Rename…",
                        on_click=lambda: self._on_rename_haystack(context),
                    )
                    # Disable rename if no haystack is currently loaded.
                    if not self._get_active_haystack_name(context):
                        rename_item.props("disable")

    def _render_add_bar(self, context: SessionContext) -> None:
        """Slim + button row matching graph entry width and alignment."""
        with ui.row().classes("w-full px-2 py-1.5 items-center justify-center rounded hw-list-item-hover"):
            with ui.button(icon="add").props("flat dense size=sm").classes("w-full"):
                with ui.menu():
                    ui.menu_item(
                        "New Graph",
                        on_click=lambda: self._on_new(context),
                    )
                    ui.menu_item(
                        "Load Graph…",
                        on_click=lambda: self._on_open_graph(context),
                    )

    # ------------------------------------------------------------------
    # list
    # ------------------------------------------------------------------

    def _render_list(self, context: SessionContext) -> None:
        if self._list_container is None:
            return
        self._list_container.clear()
        self._delete_notice_popups()
        self._meters = {}

        app = context.app
        if app is None:
            with self._list_container:
                hui.hint("Graph manager not available").classes("p-2 italic")
            return

        hs = context.app_data[HaystackState]
        graphs = hs.entries_of_kind(EntryKind.GRAPH)
        macros = hs.entries_of_kind(EntryKind.MACRO)

        with self._list_container:
            if not graphs:
                hui.hint("No graphs open").classes("p-2 italic")
            else:
                for entry in graphs:
                    self._render_entry(entry, context)

            # A second list, not more rows: a macro document is not part of this
            # haystack and cannot be run, so it does not belong among the
            # entries the play controls and the TOML apply to.
            if macros:
                hui.section_label("Macros")
                for entry in macros:
                    self._render_entry(entry, context)

            if context.can_edit():
                self._render_add_bar(context)

        self._samplers = {eid: s for eid, s in self._samplers.items() if eid in self._meters}
        if self._meter_timer is not None:
            self._meter_timer.active = bool(self._meters)

    def _render_entry(self, entry: GraphEntry, context: SessionContext) -> None:
        is_active = entry.graph is context.data[EditState].active_graph
        can_edit = context.can_edit()
        can_operate = context.can_access(AccessTier.OPERATE)
        is_unsaved = entry.unsaved or entry.path is None
        is_executing = entry.is_executing

        # Row classes — active highlight or hover, plus execution tint
        row_classes = "w-full px-2 py-1.5 cursor-pointer items-center gap-2 rounded "
        if is_active:
            row_classes += "hw-list-item-active "
        else:
            row_classes += "hw-list-item-hover "

        # Execution state: left border accent
        row_style = "border-left: 3px solid transparent;"
        if is_executing:
            row_style = "border-left: 3px solid var(--hw-success);"

        # Capture binding_id (string) rather than the GraphEntry object so
        # handlers re-resolve through the live HaystackState. After a
        # haystack hot-reload the captured entry would otherwise point at
        # a disposed GraphEntry — clicking play would spawn an orphan
        # interpreter the new registry never sees.
        eid = entry.binding_id

        with (
            ui.row()
            .classes(row_classes)
            .style(row_style)
            .on("click", lambda e, eid=eid: self._on_select(eid, context))
        ) as row:
            # Test id for scripted clients (browser tests, documentation scenes): keyed by
            # the binding id, as the entry's editor tab is.
            row.props["data-testid"] = f"haystack-entry:{eid}"
            # Play / stop execution toggle. A macro document has no EVENT node
            # to run, so it carries its kind's icon instead of a control whose
            # only answer would be a refusal.
            if not entry.kind.is_executable():
                ui.icon(hui.icon.macro, size="16px").classes("hw-text-dim").tooltip(
                    "A macro is run by placing it in a graph"
                )
            elif not can_operate:
                # The row's execution border still shows a running graph.
                pass
            elif is_executing:
                hui.icon_action(
                    hui.icon.execution_stop,
                    tooltip="Stop execution",
                    on_click=lambda eid=eid: self._on_stop_execution(eid, context),
                )
            else:
                hui.icon_action(
                    hui.icon.execution_start,
                    tooltip="Start execution",
                    on_click=lambda eid=eid: self._on_start_execution(eid, context),
                )

            self._render_notices(eid, context)
            self._render_example_warning(entry)

            # Dirty dot — amber when unsaved, hidden when clean
            if is_unsaved:
                ui.element("div").classes("w-2 h-2 rounded-full flex-shrink-0 bg-amber-400").style(
                    "border: 1px solid var(--hw-border);"
                )

            # Name (+ subtitle for untitled entries only)
            with ui.column().classes("flex-1 gap-0 min-w-0"):
                name_classes = "text-sm truncate font-medium " + (
                    "hw-text-body" if is_active else "hw-text-muted"
                )
                ui.label(entry.display_name).classes(name_classes)
                if entry.path is None:
                    ui.label("not saved").classes("text-xs hw-text-warning-dim")
                elif not _in_a_volume(entry.path):
                    ui.label("outside every volume: this machine only").classes(
                        "text-xs hw-text-warning-dim truncate"
                    ).mark("haystack-outside-volumes")

            # Save icon — paired with the dirty dot; only when unsaved.
            if is_unsaved and can_edit:
                hui.icon_action(
                    hui.icon.save,
                    tooltip="Save",
                    on_click=lambda eid=eid: self._on_entry_save(eid, context),
                )

            # Flow meter — where the overflow menu is while the graph runs.
            if is_executing and self._flow_meters_enabled():

                def name_of(node_id: str, entry_: GraphEntry = entry) -> str:
                    return self._flow_name(entry_, node_id)

                view = FlowMeterView(name_of)
                view.build()
                self._meters[eid] = view

            # Overflow menu — hidden during execution
            if can_edit and not is_executing:
                with (
                    ui.button(icon="more_vert")
                    .props("flat round dense size=xs")
                    .classes("flex-shrink-0")
                    .on("click.stop", lambda: None)
                ):
                    with ui.menu():
                        ui.menu_item(
                            "Save",
                            on_click=lambda eid=eid: self._on_entry_save(eid, context),
                        )
                        # Save-as and Rename change a file's stem. A macro's
                        # stem IS its registry key, so either would orphan
                        # every placement of it — `haywire rename` is the
                        # supported path.
                        if entry.kind.is_haystack_member():
                            ui.menu_item(
                                "Save as…",
                                on_click=lambda eid=eid: self._on_entry_save_as(eid, context),
                            )
                            ui.menu_item(
                                "Save as Example…",
                                on_click=lambda eid=eid: self._on_entry_save_as_example(eid, context),
                            ).mark("entry-save-as-example")
                            ui.menu_item(
                                "Rename…",
                                on_click=lambda eid=eid: self._on_entry_rename(eid, context),
                            )
                        ui.separator()
                        ui.menu_item(
                            "Release from memory" if not entry.kind.is_haystack_member() else "Remove",
                            on_click=lambda eid=eid: self._on_entry_delete(eid, context),
                        )

    # ------------------------------------------------------------------
    # flow meters
    # ------------------------------------------------------------------

    def _flow_meters_enabled(self) -> bool:
        """Return whether the library setting shows flow meters; on when the setting cannot be read."""
        from haybale_haystack.settings.flow_meter_settings import FlowMeterSettings

        try:
            return bool(FlowMeterSettings().show)
        except Exception:
            return True

    @staticmethod
    def _flow_name(entry: GraphEntry, node_id: str) -> str:
        """Return the name of the EVENT node that roots a Flow, or its id when the node is gone."""
        try:
            wrapper = entry.graph.get_node_wrapper(node_id)
            return wrapper.node.display_label if wrapper is not None else node_id
        except Exception:
            return node_id

    def _sample_meters(self, context: SessionContext) -> None:
        """Read the running graphs' flow counters and update their meters; runs on the editor's timer."""
        for eid, view in list(self._meters.items()):
            entry = self._resolve_entry(eid, context)
            interpreter = entry.interpreter if entry is not None else None
            if interpreter is None or not interpreter.is_executing:
                continue
            try:
                sampler = self._samplers.setdefault(eid, FlowMeterSampler())
                view.update(sampler.update(interpreter.flow_metrics()))
            except Exception:
                logger.debug("Flow meter sample failed for %s", eid, exc_info=True)

    # ------------------------------------------------------------------
    # graph notices
    # ------------------------------------------------------------------

    def _delete_notice_popups(self) -> None:
        for popup in self._notice_popups:
            popup.delete()
        self._notice_popups.clear()

    def _visible_notices(self, binding_id: str, context: SessionContext) -> list[GraphNotice]:
        """Return the notices on a graph that this editor has not dismissed."""
        posted = list(context.app_data[GraphAppState].notices(binding_id))
        return [n for n in posted if (binding_id, n.key) not in self._dismissed_notices]

    def _render_notices(self, binding_id: str, context: SessionContext) -> None:
        """Draw the notice icon, tinted warning, and the popup listing each notice and its action."""
        notices = self._visible_notices(binding_id, context)
        if not notices:
            return
        popup = Popup(
            title="Notices", width="26rem", closable=True, backdrop_click_close=True, escape_close=True
        )
        self._notice_popups.append(popup)
        with popup:
            for notice in notices:
                self._render_notice_line(binding_id, notice, popup, context)
        icons = {n.icon for n in notices}
        shared = icons.pop() if len(icons) == 1 else None
        btn = ui.button().props("flat round dense size=xs data-hw-mark=graph-notice")
        with btn:
            # The icon carries the opt-out: the .hw-panel dim rule beats an inline colour.
            ui.icon(shared or hui.icon.notice).classes("hw-use-props-color hw-text-warning")
        btn.tooltip("\n".join(n.text for n in notices))
        btn.on("click.stop", popup.open)

    @staticmethod
    def _render_example_warning(entry: GraphEntry) -> None:
        """Draw a warning triangle when the last save found the example would not travel.

        No tooltip: the problems are lines of text, read in the dialog a click opens.
        """
        problems = list(entry.example_problems)
        if not problems or entry.path is None:
            return
        path = entry.path
        btn = ui.button().props("flat round dense size=xs data-hw-mark=example-travel-warning")
        with btn:
            # The icon carries the opt-out: the .hw-panel dim rule beats an inline colour.
            ui.icon(hui.icon.warning).classes("hw-use-props-color hw-text-warning")
        btn.on("click.stop", lambda: show_travel_problems(path, problems))

    def _render_notice_line(
        self, binding_id: str, notice: GraphNotice, popup: Popup, context: SessionContext
    ) -> None:
        with (
            ui.column()
            .classes("w-full gap-1 p-2 rounded")
            .style(
                "border-left: 3px solid var(--hw-warning);"
                " background: color-mix(in srgb, var(--hw-warning) 12%, transparent)"
            )
        ):
            with ui.row().classes("w-full items-start gap-2 no-wrap"):
                ui.icon(notice.icon or hui.icon.notice, size="sm").classes(
                    "hw-use-props-color hw-text-warning"
                ).props("data-hw-mark=graph-notice-line-icon")
                ui.label(notice.text).classes("flex-1 min-w-0 text-sm")
                if notice.dismissable:
                    hui.icon_action(
                        hui.icon.close,
                        tooltip="Dismiss",
                        on_click=lambda k=notice.key: self._dismiss_notice(binding_id, k, context),
                    )
            if notice.action is not None and notice.action_label and context.can_access(notice.requires):
                with ui.row().classes("w-full justify-end"):
                    hui.button(
                        notice.action_label,
                        on_click=lambda n=notice: self._run_notice_action(n, popup, context),
                    ).props("data-hw-mark=graph-notice-action").classes("w-auto")

    def _run_notice_action(self, notice: GraphNotice, popup: Popup, context: SessionContext) -> None:
        """Run a notice's action with this session's context, then close the popup."""
        client = ui.context.client
        popup.close()
        if notice.action is None:
            return
        try:
            notice.action(context)
        except Exception as exc:
            logger.warning(f"HaystackEditor: notice action {notice.key} failed: {exc}")
            with client:
                ui.notify(f"{notice.action_label or 'Action'} failed: {exc}", type="negative")

    def _dismiss_notice(self, binding_id: str, key: str, context: SessionContext) -> None:
        """Hide a notice in this editor instance only."""
        self._dismissed_notices.add((binding_id, key))
        # The list redraw deletes the popup (and this button's slot) holding the handler.
        self._render_list(context)

    # ------------------------------------------------------------------
    # per-entry file actions
    # ------------------------------------------------------------------

    def _resolve_entry(self, binding_id: str, context: SessionContext) -> GraphEntry | None:
        """Re-resolve a captured binding_id against the live HaystackState.

        Returns None and notifies the user if the entry is gone (e.g. the
        haystack was hot-reloaded since the row was rendered). All row
        handlers go through this so a stale lambda click can never act
        on a disposed GraphEntry.
        """
        hs = context.app_data[HaystackState]
        entry = hs.get_by_id(binding_id)
        if entry is None:
            ui.notify("Graph no longer available — list refreshed", type="info", position="top-right")
        return entry

    def _on_entry_save(self, binding_id: str, context: SessionContext) -> None:
        """Save a graph; opens save-as dialog if untitled.

        A macro document (``.hwm``) is a file in its library, so saving one
        needs admin, the tier writing into a library needs.
        """
        if not context.can_edit():
            ui.notify("Saving needs edit access", type="warning", position="top-right")
            return
        app = context.app
        if app is None:
            ui.notify("Graph manager not available", type="warning")
            return
        entry = self._resolve_entry(binding_id, context)
        if entry is None:
            return
        if entry.path is not None and entry.path.suffix == MacroRegistry.SUFFIX:
            if _refused(context, AccessTier.ADMIN, "Saving a macro"):
                return

        hs = context.app_data[HaystackState]
        if entry.path is not None:
            # save_graph marks the entry clean, which fires GraphDataMutated →
            # @redraw_on rebuilds _render_list and clears _list_container,
            # deleting *this* row (and the slot this handler runs in). Capture
            # the client first so the post-save notify resolves against the
            # surviving client context instead of the now-deleted row slot.
            client = ui.context.client
            success = hs.save_graph(entry)
            with client:
                if success:
                    ui.notify(f"Saved: {entry.path.name}", type="positive", position="top-right")
                else:
                    ui.notify("Save failed", type="negative", position="top-right")
            return

        # No path — open save-as dialog
        hs = context.app_data[HaystackState]

        def _save_fn(save_path: Path) -> bool:
            return hs.save_graph(entry, save_as=save_path)

        def _on_success(save_path: Path) -> None:
            if entry.graph is context.data[EditState].active_graph:
                context.data[EditState].active_graph_path = save_path
                session = context.session
                if session:
                    session.publish(ActiveGraphMoved())

        open_graph_save_as_dialog(app=app, entry=entry, save_fn=_save_fn, on_success=_on_success)

    def _on_entry_save_as(self, binding_id: str, context: SessionContext) -> None:
        """Always open the save-as dialog."""
        if not context.can_edit():
            ui.notify("Saving needs edit access", type="warning", position="top-right")
            return
        app = context.app
        if app is None:
            ui.notify("Graph manager not available", type="warning")
            return
        entry = self._resolve_entry(binding_id, context)
        if entry is None:
            return
        hs = context.app_data[HaystackState]

        def _save_fn(save_path: Path) -> bool:
            return hs.save_graph(entry, save_as=save_path)

        def _on_success(save_path: Path) -> None:
            if entry.graph is context.data[EditState].active_graph:
                context.data[EditState].active_graph_path = save_path
                session = context.session
                if session:
                    session.publish(ActiveGraphMoved())

        open_graph_save_as_dialog(app=app, entry=entry, save_fn=_save_fn, on_success=_on_success)

    def _on_entry_save_as_example(self, binding_id: str, context: SessionContext) -> None:
        """Save the graph into the example folder of one of the project's libraries."""
        if not context.can_edit():
            ui.notify("Saving needs edit access", type="warning", position="top-right")
            return
        app = context.app
        entry = self._resolve_entry(binding_id, context)
        if app is None or entry is None:
            return
        targets = example_targets(get_library_system().get_library_registry(), Path(app.workspace_root))
        if not targets:
            ui.notify(
                "This project has no library of its own to save an example for",
                type="warning",
                position="top-right",
            )
            return
        hs = context.app_data[HaystackState]

        def _save_fn(save_path: Path) -> bool:
            return hs.save_graph(entry, save_as=save_path)

        def _on_success(save_path: Path) -> None:
            if entry.graph is context.data[EditState].active_graph:
                context.data[EditState].active_graph_path = save_path
                session = context.session
                if session:
                    session.publish(ActiveGraphMoved())

        graph_name = getattr(entry.editor.graph, "name", None) or (entry.path.stem if entry.path else "")
        open_save_as_example_dialog(
            targets=targets, graph_name=graph_name, save_fn=_save_fn, on_success=_on_success
        )

    def _on_entry_rename(self, binding_id: str, context: SessionContext) -> None:
        """Rename: inline edit for file-backed graphs, save-as for untitled."""
        if _refused(context, AccessTier.EDIT, "Renaming"):
            return
        entry = self._resolve_entry(binding_id, context)
        if entry is None:
            return
        if entry.is_executing:
            ui.notify("Stop execution before renaming", type="warning")
            return
        if entry.path is None:
            # Untitled → redirect to save-as (re-resolve again inside)
            self._on_entry_save_as(binding_id, context)
            return
        self._open_rename_dialog(entry, context)

    def _on_entry_delete(self, binding_id: str, context: SessionContext) -> None:
        """Remove a graph entry from the haystack.

        Dirty entries (modified or never-saved) get a discard-and-remove
        confirmation that warns about losing unsaved work. Clean entries
        get a milder confirm that calls out that the file stays on disk.
        """
        if _refused(context, AccessTier.EDIT, "Removing"):
            return
        entry = self._resolve_entry(binding_id, context)
        if entry is None:
            return
        if entry.is_executing:
            ui.notify("Stop execution before removing", type="warning")
            return
        app = context.app
        if app is None:
            ui.notify("Graph manager not available", type="warning")
            return

        is_dirty = entry.unsaved or entry.path is None
        if is_dirty:
            if entry.path is not None:
                message = f'"{entry.display_name}" has unsaved changes. Discard them?'
            else:
                message = "This graph has never been saved. Discard it?"
            confirm_label = "Discard"
        else:
            message = f'Remove "{entry.display_name}" from this haystack? The file stays on disk.'
            confirm_label = "Remove"

        confirm_modal(
            title="Remove graph?",
            message=message,
            confirm_label=confirm_label,
            danger=True,
            on_confirm=lambda: self._remove_entry(entry, context),
        )

    def _remove_entry(self, entry: GraphEntry, context: SessionContext) -> None:
        """Tear down a graph entry: stop execution, remove, notify.

        Pre-condition: ``entry`` is not executing and the haystack is available.
        Callers are responsible for the ``is_executing`` guard
        and for any dirty-state confirmation flow before invoking this.
        """
        is_active = entry.graph is context.data[EditState].active_graph
        removed_id = entry.binding_id  # capture before remove_entry drops

        # Stop execution if running (defensive — should already be stopped)
        entry.stop_execution()

        # Remove from haystack
        hs = context.app_data[HaystackState]
        hs.remove_entry(entry)

        session = context.session
        if session is not None:
            # Fan tab-close to every session: peer sessions might have a
            # GraphEditor open on this entry, and the entity is gone for
            # everyone. BroadcastClose is the cross-session sibling of
            # Close — each session's AppShell handles it locally.
            # Peer haystack-derived views (the list, etc.) refresh via
            # the GraphDataMutated broadcast that HaystackState.remove_entry
            # fires — no separate observation signal needed.
            session.publish(BroadcastClose(binding_id=removed_id))

        # If it was the active graph, clear the active graph → empty state
        if is_active:
            edit_state = context.data[EditState]
            edit_state.active_graph = None
            edit_state.active_graph_path = None
            edit_state.active_route = None
            context.level_mode = LevelMode.VIEW
            if session:
                session.publish(ActiveGraphMoved())

        ui.notify(f"Removed: {entry.display_name}", type="info", position="top-right")

    # ------------------------------------------------------------------
    # rename dialog
    # ------------------------------------------------------------------

    def _open_rename_dialog(self, entry: GraphEntry, context: SessionContext) -> None:
        """Open a modal to rename a graph entry.

        Pre-condition: ``entry.path`` is not None. Untitled entries are
        redirected to Save-As by the caller.
        """
        assert entry.path is not None, "_open_rename_dialog requires a file-backed entry"
        current_stem = entry.path.stem
        parent = entry.path.parent

        # Collect stems of sibling .haywire files; rename_graph refuses to
        # overwrite, so disable confirm on collision up front.
        existing_stems = [sibling.stem for sibling in parent.glob("*.haywire") if sibling != entry.path]

        def _do_rename(new_name: str) -> None:
            if new_name == current_stem:
                return  # no-op
            hs = context.app_data[HaystackState]
            success = hs.rename_graph(entry, new_name)
            if not success:
                ui.notify("Rename failed", type="negative", position="top-right")
                return
            session = context.session
            if entry.graph is context.data[EditState].active_graph:
                if entry.path:
                    context.data[EditState].active_graph_path = entry.path
                    if session:
                        session.publish(ActiveGraphMoved())
                    ui.notify(f"Renamed to: {entry.path.name}", type="positive", position="top-right")

        rename_modal(
            title="Rename Graph",
            value=current_stem,
            existing=existing_stems,
            classify={"same": "Rename", "changed": "Rename", "existing": "Name taken"},
            allow_overwrite=False,
            on_confirm=_do_rename,
        )

    # ------------------------------------------------------------------
    # actions (new graph / select)
    # ------------------------------------------------------------------

    def _on_new(self, context: SessionContext) -> None:
        """Create a new unnamed graph and activate it."""
        if _refused(context, AccessTier.EDIT, "A new graph"):
            return
        app: IAppState = context.app
        session = context.session
        if app is None or session is None:
            return

        hs = context.app_data[HaystackState]
        entry = hs.create_new()
        session.publish(
            Reveal(
                editor=GraphEditor,
                binding_id=entry.binding_id,
                label=entry.display_name,
            )
        )

    def _on_select(self, binding_id: str, context: SessionContext) -> None:
        """Activate an existing graph entry."""
        session = context.session
        if session is None:
            return
        entry = self._resolve_entry(binding_id, context)
        if entry is None:
            return
        session.publish(
            Reveal(
                editor=GraphEditor,
                binding_id=entry.binding_id,
                label=entry.display_name,
            )
        )

    # ------------------------------------------------------------------
    # execution actions
    # ------------------------------------------------------------------

    def _on_start_execution(self, binding_id: str, context: SessionContext) -> None:
        """Start execution on a graph entry."""
        if _refused(context, AccessTier.OPERATE, "Starting and stopping"):
            return
        entry = self._resolve_entry(binding_id, context)
        if entry is None:
            return
        hs = context.app_data[HaystackState]
        result = hs.start_execution(entry)
        if not result.ok:
            ui.notify(
                f"Cannot start '{entry.display_name}': {result.error}",
                type="negative",
            )
        self._notify_data_mutated(context)

    def _on_stop_execution(self, binding_id: str, context: SessionContext) -> None:
        """Stop execution on a graph entry."""
        if _refused(context, AccessTier.OPERATE, "Starting and stopping"):
            return
        entry = self._resolve_entry(binding_id, context)
        if entry is None:
            return
        hs = context.app_data[HaystackState]
        hs.stop_execution(entry)
        self._notify_data_mutated(context)

    # ------------------------------------------------------------------
    # haystack actions
    # ------------------------------------------------------------------

    def _on_save_haystack(self, context: SessionContext) -> None:
        """Save the current set of open graphs as a haystack ("Save As…"); refused below edit."""
        if not context.can_edit():
            ui.notify("Saving needs edit access", type="warning", position="top-right")
            return
        app: IAppState = context.app
        if app is None:
            ui.notify("Graph manager not available", type="warning")
            return

        hs = context.app_data[HaystackState]

        def _do_save(name: str) -> None:
            active_path = context.data[EditState].active_graph_path
            hs.save_haystack(name, active_path=active_path)
            # hs.save_haystack broadcasts GraphDataMutated; the editor
            # redraws and the header chrome reflects the new clean state.
            ui.notify(f"Haystack '{name}' saved", type="positive")

        rename_modal(
            title="Save Haystack",
            value=self._get_active_haystack_name(context) or "untitled",
            existing=hs.list_haystacks(),
            on_confirm=_do_save,
        )

    def _on_save_haystack_in_place(self, context: SessionContext) -> None:
        """Save the currently-loaded haystack without prompting.

        Falls through to :meth:`_on_save_haystack` (the Save-As modal) when
        no haystack is loaded — there's nothing to overwrite, so the user
        has to name it. Refused below edit.
        """
        if not context.can_edit():
            ui.notify("Saving needs edit access", type="warning", position="top-right")
            return
        active = self._get_active_haystack_name(context)
        if not active:
            self._on_save_haystack(context)
            return

        app: IAppState = context.app
        if app is None:
            ui.notify("Graph manager not available", type="warning")
            return

        hs = context.app_data[HaystackState]
        active_path = context.data[EditState].active_graph_path
        # save_haystack clears _haystack_dirty, triggering a redraw that
        # rebuilds _render_header and deletes this save icon's slot. Capture
        # the client first so the notify resolves against the surviving client
        # context instead of the now-deleted header slot.
        client = ui.context.client
        hs.save_haystack(active, active_path=active_path)
        with client:
            ui.notify(f"Haystack '{active}' saved", type="positive")

    def _on_load_haystack(self, context: SessionContext) -> None:
        """Load a haystack, replacing all currently open graphs."""
        if _refused(context, AccessTier.EDIT, "Loading a haystack"):
            return
        app: IAppState = context.app
        if app is None:
            ui.notify("Graph manager not available", type="warning")
            return

        hs = context.app_data[HaystackState]
        haystacks = hs.list_haystacks()

        if not haystacks:
            ui.notify("No haystacks found", type="info")
            return

        def _do_load(name: str) -> None:
            # hs.load_haystack does NOT clear existing entries — that
            # responsibility lives at the caller. Clear first so the
            # loaded set replaces, not appends.
            for existing in list(hs.all_entries()):
                hs.remove_entry(existing)

            active_path = hs.load_haystack(name)

            # Resolve the active entry from the returned absolute path,
            # falling back to the first entry if missing/None.
            active_entry: GraphEntry | None = None
            if active_path is not None:
                active_entry = hs.get_by_path(active_path)
            if active_entry is None:
                entries = hs.all_entries()
                if entries:
                    active_entry = entries[0]

            session = context.session
            if active_entry is not None and session is not None:
                session.publish(
                    Reveal(
                        editor=GraphEditor,
                        binding_id=active_entry.binding_id,
                        label=active_entry.display_name,
                    )
                )

            # hs.load_haystack broadcasts GraphDataMutated (via the
            # per-entry open_graph calls); the editor redraws and the
            # header chrome reflects the freshly-loaded clean state.
            ui.notify(f"Haystack '{name}' loaded", type="positive")

        pick_modal(
            title="Load Haystack",
            options=haystacks,
            confirm_label="Load",
            on_confirm=_do_load,
        )

    # ------------------------------------------------------------------
    # open graph dialog
    # ------------------------------------------------------------------

    def _on_open_graph(self, context: SessionContext) -> None:
        """Open a dialog to pick an existing .haywire file to load into the haystack.

        Loading only adds the entry to the haystack list — it does NOT reveal
        a GraphEditor tab. The user opens it in an editor by selecting the
        new entry from the list once it appears.
        """
        if _refused(context, AccessTier.EDIT, "Loading a graph"):
            return
        app = context.app
        if app is None:
            ui.notify("Graph manager not available", type="warning")
            return

        hs = context.app_data[HaystackState]
        workspace_root = Path(getattr(app, "workspace_root", str(Path.home())))

        def _do_load(picked: VolumePath) -> None:
            try:
                path = resolve_volume_path(picked)
            except VolumeError as exc:
                ui.notify(str(exc), type="negative")
                return
            hs.open_graph(path)
            ui.notify(f"Loaded: {path.name}", type="positive", position="top-right")

        # The page layout: the menu row whose handler this is closes with its menu.
        with ui.context.client.layout:
            hui.volume_browser(
                title="Load Graph",
                on_pick=_do_load,
                extensions=(".haywire",),
                start=volume_path_of(default_save_dir(workspace_root)),
                disabled=[entry.path for entry in hs.all_entries() if entry.path is not None],
            )

    # ------------------------------------------------------------------
    # rename haystack dialog
    # ------------------------------------------------------------------

    def _get_active_haystack_name(self, context: SessionContext) -> str | None:
        """Return the currently-active haystack name (or None).

        Reads ``HaystackSettings.last_haystack_name`` — the authoritative location.
        """
        from haybale_haystack.settings.haystack_settings import HaystackSettings

        try:
            settings = HaystackSettings()
        except Exception:
            return None
        name = settings.last_haystack_name
        return name or None

    def _on_rename_haystack(self, context: SessionContext) -> None:
        """Open a modal to rename the current haystack."""
        if _refused(context, AccessTier.EDIT, "Renaming"):
            return
        old_name = self._get_active_haystack_name(context)
        if not old_name:
            ui.notify("No haystack is currently loaded", type="warning")
            return

        app = context.app
        if app is None:
            ui.notify("Graph manager not available", type="warning")
            return

        hs = context.app_data[HaystackState]

        def _do_rename(new_name: str) -> None:
            if new_name == old_name:
                return
            if not hs.rename_haystack(old_name, new_name):
                ui.notify("Rename failed", type="negative", position="top-right")
                return
            ui.notify(f"Haystack renamed to '{new_name}'", type="positive")

        rename_modal(
            title="Rename Haystack",
            value=old_name,
            existing=hs.list_haystacks(),
            classify={"same": "Rename", "changed": "Rename", "existing": "Name taken"},
            allow_overwrite=False,
            on_confirm=_do_rename,
        )

    def _notify_data_mutated(self, context: SessionContext) -> None:
        """Fire ``GraphDataMutated`` cross-session.

        Used for non-mutating UI events that nonetheless want every
        HaystackEditor to redraw — currently just start/stop execution
        (the executing flag is per-row chrome, not a registry change).
        Mutating call sites don't need this: ``HaystackState`` itself
        broadcasts ``GraphDataMutated`` from every mutator.
        """
        session = context.session
        if session:
            session.publish(GraphDataMutated())

    # ------------------------------------------------------------------
    # cleanup
    # ------------------------------------------------------------------

    def cleanup(self) -> None:
        self._delete_notice_popups()
        self._meters = {}
        self._samplers = {}
        self._meter_timer = None
        self._list_container = None
