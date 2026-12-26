from __future__ import annotations

import logging
from pathlib import Path

from haybale_graph_editor.states.graph_app_state import GraphAppState
from haybale_haystack.graph_entry import EntryKind, GraphEntry
from haybale_haystack.settings.haystack_settings import HaystackSettings
from haywire.api.workbench import (
    AppState,
    BaseGraph,
    BroadcastClose,
    GraphDataMutated,
    GraphUnsavedChanged,
    example_targets,
    get_library_state_container,
    state,
)
from haywire.core.di.config import get_library_system
from haywire.core.execution.compile_result import CompileResult
from haywire.core.graph.editor import Editor
from haywire.core.graph.types import ChangeReason
from haywire.core.graph.validation import ValidationResult
from haywire.core.node.factory import NodeFactory
from haywire.core.state import LibraryStateContainer

logger = logging.getLogger(__name__)


@state(label="Haystack State", description="In-memory registry of open graphs, one entry per file path.")
class HaystackState(AppState):
    """In-memory registry of open graphs (one entry per file path).

    Validation broadcast goes directly via ``SignalDispatcher``.
    Haystack file load/dump live in ``persistence.py``
    """

    def __init__(self) -> None:
        super().__init__()
        self._entries: dict[str, GraphEntry] = {}
        self._haystack_dirty: bool = False

        # Dependencies resolved in on_enable. _dispatcher is NOT among
        # them: AppState's base class provides it as a container-stamped
        # weakref (see haywire/core/state/base.py), dereffed via self._dispatcher().
        self._workspace_root: Path | None = None
        self._node_factory: NodeFactory | None = None
        self._library_state_container: LibraryStateContainer | None = None

        # Reference to the shared graph registry; populated in on_enable.
        # Direct attribute (not in app_data dict) for fast access from
        # save / open / remove hot paths.
        self._graph_app_state: GraphAppState | None = None

        self._haystack_settings: HaystackSettings = HaystackSettings()

    # ------------------------------------------------------------------
    # AppState lifecycle
    # ------------------------------------------------------------------

    def on_enable(self) -> None:
        """Resolve ambient dependencies; rehydrate from settings."""
        from haywire.core.di.context import get_node_factory, get_workspace_root

        self._workspace_root = get_workspace_root()
        self._node_factory = get_node_factory()
        self._library_state_container = get_library_state_container()

        # Acquire the shared graph registry. Order is safe: graph_editor
        # library is listed in our dependencies, so its AppState is
        # instantiated before ours.
        self._graph_app_state = self._library_state_container.get(GraphAppState)

        # Rehydrate from last_haystack_name (best-effort).
        # Use self.load_haystack — not the free persistence.load_haystack —
        # so _haystack_dirty is cleared at the end. The free function calls
        # state.open_graph per entry, each of which marks dirty; without
        # the wrapping clear the haystack would appear permanently dirty
        # from the moment startup completes even though the in-memory set
        # exactly mirrors the TOML.
        last = self._haystack_settings.last_haystack_name
        if last:
            try:
                self.load_haystack(last)
                logger.info(f"HaystackState: rehydrated from '{last}'")
            except Exception as exc:
                logger.error(f"HaystackState: failed to rehydrate '{last}': {exc}")

        # Announce that the haystack is back. HaystackEditor reacts by
        # re-rendering its list against the (new) registry. Cross-session,
        # so peer sessions also refresh.
        dispatcher = self._dispatcher()
        if dispatcher is not None:
            from haybale_haystack.signals import HaystackReloaded

            try:
                dispatcher.broadcast(HaystackReloaded())
            except Exception as exc:
                logger.warning(f"HaystackState.on_enable: HaystackReloaded broadcast failed: {exc}")

    def on_disable(self) -> None:
        """Announce teardown, stop execution on every entry, release every graph, clear the registry.

        Order matters: snapshot the entry_ids and broadcast
        ``HaystackTeardown`` BEFORE clearing, so HaystackEditor receivers
        can issue a local ``Close(binding_id=eid)`` for each vanishing tab.
        Receivers don't peek at the (about-to-be-cleared) registry — the
        signal binding_id is the source of truth for the teardown set.
        A ``BroadcastClose`` per entry then closes its tabs in every window,
        also one whose Haystack editor is already gone.

        Each graph is then released as ``remove_entry`` releases it: its nodes
        no longer answer a reload of their classes.
        """
        entry_ids = tuple(self._entries.keys())

        dispatcher = self._dispatcher()
        if dispatcher is not None and entry_ids:
            from haybale_haystack.signals import HaystackTeardown

            try:
                dispatcher.broadcast(HaystackTeardown(entry_ids=entry_ids))
            except Exception as exc:
                logger.warning(f"HaystackState.on_disable: HaystackTeardown broadcast failed: {exc}")
            # While a library is disabled, its Haystack editor can leave a window before this state does.
            for binding_id in entry_ids:
                try:
                    dispatcher.broadcast(BroadcastClose(binding_id=binding_id))
                except Exception:
                    # Teardown: one close that fails must not stop the others, nor the release below.
                    logger.warning(
                        "HaystackState.on_disable: BroadcastClose(%s) failed", binding_id, exc_info=True
                    )

        for entry in list(self._entries.values()):
            try:
                entry.stop_execution()
            except Exception as exc:
                logger.warning(
                    f"HaystackState.on_disable: stop_execution failed for {entry.display_name}: {exc}"
                )
        for entry in list(self._entries.values()):
            try:
                self._release(entry)
            except Exception:
                # Teardown: a graph that fails to release must not keep the others subscribed.
                logger.warning(
                    "HaystackState.on_disable: release failed for %s", entry.display_name, exc_info=True
                )
        self._entries.clear()

    # ------------------------------------------------------------------
    # Broadcast helpers
    # ------------------------------------------------------------------

    def _broadcast_data_mutated(self) -> None:
        """Fire ``GraphDataMutated`` cross-session.

        Called from every mutator (``create_new``, ``open_graph``,
        ``save_graph``, ``rename_graph``, ``remove_entry``) and from
        the per-entry validation handler. Centralising the broadcast
        here means every haystack-mutating call site notifies peer
        sessions automatically — no need for individual UI handlers
        to remember.
        """
        dispatcher = self._dispatcher()
        if dispatcher is None:
            return

        try:
            dispatcher.broadcast(GraphDataMutated())
        except Exception as exc:
            logger.warning(f"HaystackState: GraphDataMutated broadcast failed: {exc}")

    def _broadcast_unsaved_changed(self) -> None:
        """Fire ``GraphUnsavedChanged`` cross-session."""
        dispatcher = self._dispatcher()
        if dispatcher is None:
            return

        try:
            dispatcher.broadcast(GraphUnsavedChanged())
        except Exception as exc:
            logger.warning(f"HaystackState: GraphUnsavedChanged broadcast failed: {exc}")

    def _broadcast_graph_saved(self) -> None:
        """Fire ``GraphSaved`` cross-session.

        Additive to ``_broadcast_data_mutated``: subscribers that only care
        about the write itself (a stale ``modified_at``) can subscribe here
        instead of to every node edit.
        """
        dispatcher = self._dispatcher()
        if dispatcher is None:
            return
        from haywire.core.signals import GraphSaved

        try:
            dispatcher.broadcast(GraphSaved())
        except Exception as exc:
            logger.warning(f"HaystackState: GraphSaved broadcast failed: {exc}")

    # ------------------------------------------------------------------
    # Validation handler
    # ------------------------------------------------------------------

    def _on_entry_validation(self, entry: GraphEntry, result: ValidationResult) -> None:
        """Stop execution if reassembly is required, mark unsaved, broadcast.

        Handles three concerns:

        1. Stop execution when the result requires graph reassembly, and
           restart it under autorestart. Both run through the graph's
           ``call_soon``, after the batch has released the validation lock.
        2. Mark the entry unsaved if the batch changed persisted state.
        3. Broadcast ``GraphDataMutated`` so peer sessions refresh.

        Steps 2 and 3 skip results whose every reason is a repaint, per
        ``ValidationResult.requires_save``. Such a result carries no data worth
        saving, and announcing it as a data mutation has two costs: the graph
        is marked unsaved for a change no save would record, and every panel
        with ``redraw_on=(GraphDataMutated,)`` rebuilds.

        A result whose saved changes are all value edits (``NODE_VALUE_CHANGED``,
        ``GRAPH_CONTENT_CHANGED``) broadcasts ``GraphUnsavedChanged`` instead,
        and only when it turns the entry unsaved or changes its undo/redo
        availability or an undo or redo happened since
        (:attr:`GraphEntry.last_undo_availability`), so the panel
        being typed into is never rebuilt by its own edits and a drag that
        amends one step broadcasts nothing.
        """
        if entry.is_executing and result.has_changes() and result.graph is not None:
            if result.graph.requires_graph_reassembly():
                # Stopping waits for runner threads, whose frames may need the
                # validation lock this batch holds. See ADR 0064.
                entry.graph._validation.call_soon(lambda: self._restart_after_reassembly(entry))

        if result.requires_save():
            was_unsaved = entry.unsaved
            entry.unsaved = True
            # An undo that restored a value already in place runs no validation, so the
            # availability it changed is only visible through the count.
            availability = (
                entry.editor.can_undo(),
                entry.editor.can_redo(),
                entry.editor.history_manager.undo_redo_count,
            )
            availability_changed = availability != entry.last_undo_availability
            entry.last_undo_availability = availability
            if not self._only_value_edits(result):
                self._broadcast_data_mutated()
            elif not was_unsaved or availability_changed:
                self._broadcast_unsaved_changed()

    def _restart_after_reassembly(self, entry: GraphEntry) -> None:
        """Stop the entry's run, start it again under autorestart, and tell every session's haystack UI.

        A restart happens only when the graph compiles again; otherwise the entry stays stopped.

        Goes through this haystack's ``stop_execution`` and ``start_execution``, as
        ``GraphEntry._stop_after_bail`` does, so the haystack's dirty mark and every
        row follow the run's new state.
        """
        if not entry.is_executing:
            return
        autorestart = entry.run_settings.autorestart
        self.stop_execution(entry)
        result_compile = self.start_execution(entry) if autorestart else None
        if result_compile is not None and not result_compile.ok:
            logger.info(f"Autorestart skipped for '{entry.display_name}': {result_compile.error}")
        self._broadcast_data_mutated()

    @staticmethod
    def _only_value_edits(result: ValidationResult) -> bool:
        """Return whether every saved change in *result* is a value edit; repaints are ignored."""
        value_reasons = {ChangeReason.NODE_VALUE_CHANGED, ChangeReason.GRAPH_CONTENT_CHANGED}
        reasons = [*result.nodes.values(), *result.edges.values()]
        if result.graph is not None:
            reasons.append(result.graph)
        return all(reason in value_reasons for reason in reasons if not reason.is_visual_only())

    # ------------------------------------------------------------------
    # Graph factory (private)
    # ------------------------------------------------------------------

    def _make_graph_and_editor(self, name: str) -> tuple[BaseGraph, Editor]:
        """Construct a fresh (BaseGraph, Editor) pair for this state's deps.

        Injects ``LoopScheduler`` so the debounced validation pass — and the
        ``GraphDataMutated`` broadcast it triggers — runs on the NiceGUI main
        thread rather than a background timer thread.

        The editor takes the default ``UndoConfig``, which reads the user's
        ``UndoSettings.max_actions``. This path used to pass
        ``DEVELOPMENT_CONFIG`` — every user graph therefore ran with debug
        logging on and a hardcoded 50-step limit that ignored the setting.
        """
        from haywire.core.graph.editor import Editor
        from haywire.core.graph.scheduler import LoopScheduler

        assert self._node_factory is not None, "on_enable must run before _make_graph_and_editor"
        graph = BaseGraph(name, validation_scheduler=LoopScheduler())
        editor = Editor(graph, self._node_factory)
        return graph, editor

    # ------------------------------------------------------------------
    # Graph lifecycle
    # ------------------------------------------------------------------

    def create_new(self) -> GraphEntry:
        """Create a new untitled graph entry.

        ``HaystackSettings.new_counter`` supplies the ``"Untitled N"``
        display name only — identity comes from the graph's own transient
        ``graph_id`` (see :attr:`GraphEntry.binding_id`).
        """
        counter = self._haystack_settings.new_counter
        name = f"Untitled {counter}"
        self._haystack_settings.new_counter = counter + 1

        graph, editor = self._make_graph_and_editor(name)
        entry = GraphEntry(graph=graph, editor=editor, path=None, haystack=self)
        binding_id = entry.binding_id  # graph.graph_id while path is None
        self._entries[binding_id] = entry
        self._subscribe_validation(entry)
        if self._graph_app_state is not None:
            self._graph_app_state.register(entry)
        logger.info(f"HaystackState: created new entry '{name}' ({binding_id})")
        self._broadcast_data_mutated()
        self._mark_haystack_dirty()
        return entry

    def open_graph(self, path: Path) -> GraphEntry:
        """Open a .haywire file as a member of this haystack, reusing an open entry.

        On first open: constructs graph/editor, calls ``graph.load_from_file``
        then ``graph.force_validation`` to flush the load-time validation queue
        *before* subscribing the handler (otherwise loaded-state events would
        mark the entry unsaved).
        """
        return self._open_document(path, EntryKind.GRAPH)

    def open_macro(self, path: Path) -> GraphEntry:
        """Open a ``.hwm`` macro document for editing, reusing an open entry.

        The entry is editable, saveable and undoable like any graph, but it is
        not a member of this haystack: no haystack lists it, so it does not
        reopen on the next launch, and it cannot be executed. It stays in memory
        until ``remove_entry`` releases it.

        Reusing an already-open entry matters more here than for a graph: two
        browser sessions share one entry, so a second Edit Macro… must not
        reload the file over unsaved edits the first is still holding.
        """
        return self._open_document(path, EntryKind.MACRO)

    def open_macro_with(self, path: Path, document: dict) -> GraphEntry:
        """Open the macro at ``path`` holding ``document`` instead of the file's contents.

        The entry is unsaved and nothing is written: a save writes ``document``,
        as edited since, to ``path``. A clean entry already open for ``path`` is
        reused, so a tab showing it shows the new contents; its undo history is
        cleared, since it describes contents that are gone.

        Args:
            path: The ``.hwm`` file the entry saves to.
            document: A macro document, as ``macro_document`` returns.

        Raises:
            ValueError: If the entry open for ``path`` has unsaved edits, or
                ``document`` could not be loaded. After a failed load an entry
                already open for ``path`` holds the file's contents again, clean,
                or is closed when the file cannot be read either; otherwise no
                entry is opened.
        """
        existing = self._entries.get(str(path))
        if existing is None:
            return self._open_document(path, EntryKind.MACRO, document=document)
        if existing.unsaved:
            raise ValueError(f"'{existing.display_name}' has unsaved edits")

        if not existing.graph.load_from_dict(document):
            # The failed load cleared the graph; the entry is clean, so its file is its content.
            if not existing.graph.load_from_file(str(path)):
                self.remove_entry(existing)
                raise ValueError(
                    f"'{existing.display_name}' could not be loaded, nor its file read; it was closed"
                )
            existing.graph.force_validation()
            existing.editor.history_manager.clear()
            existing.unsaved = False
            self._broadcast_data_mutated()
            raise ValueError(f"'{existing.display_name}' could not be loaded")
        existing.graph.force_validation()
        existing.editor.history_manager.clear()
        existing.unsaved = True
        self._broadcast_unsaved_changed()
        self._broadcast_data_mutated()
        return existing

    def _open_document(self, path: Path, kind: EntryKind, document: dict | None = None) -> GraphEntry:
        """Open ``path`` under ``kind``, or return the entry already holding it.

        With ``document``, the new entry holds it instead of the file's contents
        and starts unsaved.

        Raises:
            ValueError: If ``document`` could not be loaded; no entry is opened.
        """
        binding_id = str(path)
        existing = self._entries.get(binding_id)
        if existing is not None:
            return existing

        graph, editor = self._make_graph_and_editor(path.stem)
        if document is None:
            graph.load_from_file(str(path))
        elif not graph.load_from_dict(document):
            raise ValueError(f"'{path.stem}' could not be loaded")
        graph.force_validation()
        unsaved = document is not None
        entry = GraphEntry(graph=graph, editor=editor, path=path, unsaved=unsaved, haystack=self, kind=kind)
        self._entries[binding_id] = entry
        self._subscribe_validation(entry)
        if self._graph_app_state is not None:
            self._graph_app_state.register(entry)
        logger.info(f"HaystackState: opened {kind.value} {path}")
        if unsaved:
            self._broadcast_unsaved_changed()
        self._broadcast_data_mutated()
        # Only a member changes the set, so only a member dirties it.
        if kind.is_haystack_member():
            self._mark_haystack_dirty()
        return entry

    def save_graph(self, entry: GraphEntry, save_as: Path | None = None) -> bool:
        """Save ``entry``, returning True on success.

        Routes to the same implementation as ``entry.save(save_as=...)``, but
        returns a bool rather than the new binding_id string ``entry.save``
        returns on rename for the :class:`GraphContainer` protocol.
        """
        return self._save_entry(entry, save_as=save_as) is not False

    def _save_entry(self, entry: GraphEntry, save_as: Path | None = None):
        """Internal save implementation.

        Returns:
            - ``False`` on failure
            - ``None`` on save-with-no-rename (success, identity unchanged)
            - ``str`` (new binding_id) on save-as that renamed the entry

        The graph's queued validation runs first, so an edit made just before
        the save leaves the saved graph clean.

        Side effects on success:
            - writes the graph TOML to disk
            - clears ``entry.unsaved``
            - adds a fence to the entry's history, ending any value-edit merge run
            - on rename: rekeys ``self._entries`` AND
              ``self._graph_app_state``
            - broadcasts ``GraphDataMutated`` AND ``GraphSaved``
            - marks haystack dirty, for a haystack member whose path changed
            - for a file in a project library's example folder, checks it as
              ``haywire docs`` does and keeps the problems on the entry
              (``example_problems``), which the haystack row shows as a warning

        Refuses a save-as on a macro entry: a macro's filestem *is* its registry
        key, so writing it elsewhere would either orphan the key or mint a
        second macro silently. Renaming one is ``haywire rename``'s job.
        """
        if save_as is not None and not entry.kind.is_haystack_member():
            logger.info(f"Save-as refused for {entry.kind.value} '{entry.display_name}'")
            return False

        target = save_as or entry.path
        if target is None:
            return False  # untitled with no explicit path

        # A batch still queued here would run after the save and mark the saved graph unsaved.
        entry.graph.force_validation()
        success = entry.graph.save_to_file(str(target))
        if not success:
            return False

        old_path = entry.path
        entry.unsaved = False
        # The file now holds this state: a value edit after the save is a new step.
        entry.editor.add_fence()
        renamed_to: str | None = None

        if save_as is not None and save_as != entry.path:
            old_binding_id = entry.binding_id
            self._entries.pop(old_binding_id, None)
            entry.path = save_as
            self._entries[entry.binding_id] = entry
            if self._graph_app_state is not None:
                self._graph_app_state.rekey(old_binding_id, entry.binding_id)
            renamed_to = entry.binding_id

        self._check_example(entry)
        self._broadcast_data_mutated()
        self._broadcast_graph_saved()
        # The haystack TOML stores member paths, not contents: only a new path dirties it.
        if entry.kind.is_haystack_member() and entry.path != old_path:
            self._mark_haystack_dirty()
        return renamed_to  # None when no rename; str on rename

    def _check_example(self, entry: GraphEntry) -> None:
        """Check a graph just saved into a project library's example folder; keep what would not travel."""
        entry.example_problems = self._example_problems(entry.path)

    def _example_problems(self, path: Path | None) -> list[str]:
        if path is None or self._workspace_root is None or path.suffix != ".haywire":
            return []
        folder_of = path.resolve().parent
        for target in example_targets(get_library_system().get_library_registry(), self._workspace_root):
            if not folder_of.is_relative_to(target.folder.resolve()):
                continue
            try:
                return target.check(path)
            except (OSError, ValueError) as exc:
                logger.warning("Could not check the example %s: %s", path, exc)
                return []
        return []

    def rename_graph(self, entry: GraphEntry, new_name: str) -> bool:
        """Rename the underlying file (same directory, new stem).

        Writes nothing: the renamed file holds the last save, and a graph with unsaved
        edits stays unsaved.
        """
        if entry.path is None:
            return False
        new_path = entry.path.with_stem(new_name)
        if new_path == entry.path:
            return True
        if new_path.exists():
            return False  # refuse to overwrite

        try:
            entry.path.rename(new_path)
        except OSError:
            return False

        old_id = entry.binding_id
        self._entries.pop(old_id, None)
        entry.path = new_path
        self._entries[entry.binding_id] = entry
        if self._graph_app_state is not None:
            self._graph_app_state.rekey(old_id, entry.binding_id)
        self._broadcast_data_mutated()
        self._mark_haystack_dirty()
        return True

    def remove_entry(self, entry: GraphEntry) -> bool:
        """Stop execution, discard the undo history, and drop the entry from the registry.

        Does NOT delete the file on disk.
        """
        try:
            entry.stop_execution()
        except Exception as exc:
            logger.warning(f"HaystackState.remove_entry: stop_execution failed: {exc}")
        if entry.binding_id in self._entries and self._entries[entry.binding_id] is entry:
            self._release(entry)
            del self._entries[entry.binding_id]
            self._broadcast_data_mutated()
            if entry.kind.is_haystack_member():
                self._mark_haystack_dirty()
            return True
        return False

    def _release(self, entry: GraphEntry) -> None:
        """Take ``entry`` out of the shared graph registry and release its graph; ``_entries`` keeps it."""
        if self._graph_app_state is not None:
            self._graph_app_state.unregister(entry.binding_id)
        # The history holds the nodes and edges deleted from the graph; graph.cleanup() never sees them.
        entry.editor.history_manager.clear()
        entry.graph.cleanup()  # releases its nodes' factory and settings subscriptions

    # ------------------------------------------------------------------
    # Execution wrappers — UI call sites route through these so the
    # state observes start/stop transitions.
    # ------------------------------------------------------------------

    def start_execution(self, entry: GraphEntry) -> CompileResult:
        """Start ``entry``'s run and return the compile verdict; only a started run dirties the haystack."""
        result = entry.start_execution()
        # The haystack TOML stores whether each member runs: a refused start changes nothing.
        if result.ok:
            self._mark_haystack_dirty()
        return result

    def stop_execution(self, entry: GraphEntry) -> None:
        entry.stop_execution()
        self._mark_haystack_dirty()

    # ------------------------------------------------------------------
    # Lookups
    # ------------------------------------------------------------------

    def get_by_id(self, binding_id: str) -> GraphEntry | None:
        return self._entries.get(binding_id)

    def get_by_path(self, path: Path) -> GraphEntry | None:
        return self._entries.get(str(path))

    def get_by_graph(self, graph: object) -> GraphEntry | None:
        for entry in self._entries.values():
            if entry.graph is graph:
                return entry
        return None

    def all_entries(self) -> list[GraphEntry]:
        """Return a list of all open entries, of every kind (snapshot)."""
        return list(self._entries.values())

    def entries_of_kind(self, kind: EntryKind) -> list[GraphEntry]:
        """Open entries of one kind (snapshot).

        The two categories are rendered as separate lists, so the editor asks
        for one at a time rather than filtering ``all_entries`` itself.
        """
        return [entry for entry in self._entries.values() if entry.kind is kind]

    # ------------------------------------------------------------------
    # Unsaved checks
    # ------------------------------------------------------------------

    def has_unsaved(self) -> bool:
        """True if any entry has unsaved changes or no file path."""
        return any(e.unsaved or e.path is None for e in self._entries.values())

    def unsaved_entries(self) -> list[GraphEntry]:
        """Entries with unsaved changes or no file path."""
        return [e for e in self._entries.values() if e.unsaved or e.path is None]

    # ------------------------------------------------------------------
    # Named-haystack persistence — the authoritative API
    # ------------------------------------------------------------------

    def save_haystack(self, name: str, active_path: Path | None = None) -> Path:
        """Persist the current registry to the named haystack TOML.

        Writes the TOML via ``persistence.dump_haystack`` and, if settings
        are wired, updates ``HaystackSettings.last_haystack_name = name``
        so the next ``on_enable`` rehydrates from the same file.

        Clears ``_haystack_dirty`` and broadcasts ``GraphDataMutated`` so
        the HaystackEditor re-renders and removes the header's dirty
        indicator + save icon.

        Returns the path to the written TOML file.
        """
        from haybale_haystack import persistence

        assert self._workspace_root is not None, "save_haystack requires on_enable to have run"
        target = persistence.dump_haystack(self, self._workspace_root, name, active_path=active_path)
        self._haystack_settings.last_haystack_name = name
        self._haystack_dirty = False
        # State transitioned (dirty → clean); broadcast so HaystackEditor
        # redraws and the header chrome reflects the new clean state.
        self._broadcast_data_mutated()
        return target

    def load_haystack(self, name: str) -> Path | None:
        """Load the named haystack and open all graphs it lists.

        Returns the absolute path of the haystack's stored ``active_graph``
        (if any), so callers can route a ``Reveal`` to that entry. If the
        load succeeded, updates ``HaystackSettings.last_haystack_name = name``.

        Note: caller is responsible for clearing existing entries first if
        the desired semantics are "replace" rather than "merge". Mirrors
        ``persistence.load_haystack`` (which does NOT clear).
        """
        from haybale_haystack import persistence

        assert self._workspace_root is not None, "load_haystack requires on_enable to have run"
        # Check existence BEFORE delegating, so a missing-file load doesn't poison
        # last_haystack_name (persistence.load_haystack returns None silently in
        # that case; without this guard the next on_enable would try to rehydrate
        # a name whose TOML doesn't exist and warn-and-skip).
        source = persistence.haystack_path(self._workspace_root, name)
        active = persistence.load_haystack(self, self._workspace_root, name)
        if source.exists():
            self._haystack_settings.last_haystack_name = name
        # After a fresh load the in-memory set matches the TOML by
        # definition — any prior dirty signal is now stale.
        self._haystack_dirty = False
        return active

    # ------------------------------------------------------------------
    # Haystack file management — thin wrappers over persistence.*
    # ------------------------------------------------------------------

    def list_haystacks(self) -> list[str]:
        from haybale_haystack.persistence import list_haystacks as _list

        if self._workspace_root is None:
            return []
        return _list(self._workspace_root)

    def rename_haystack(self, old_name: str, new_name: str) -> bool:
        from haybale_haystack.persistence import rename_haystack as _rename

        if self._workspace_root is None:
            return False
        if not _rename(self._workspace_root, old_name, new_name):
            return False
        # Keep in-memory pointer in lockstep and broadcast so peer sessions
        # see the rename. rename was the lone mutator missing this.
        if self._haystack_settings is not None and self._haystack_settings.last_haystack_name == old_name:
            self._haystack_settings.last_haystack_name = new_name
        self._broadcast_data_mutated()
        return True

    def delete_haystack(self, name: str) -> bool:
        from haybale_haystack.persistence import delete_haystack as _delete

        if self._workspace_root is None:
            return False
        return _delete(self._workspace_root, name)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @property
    def is_haystack_dirty(self) -> bool:
        """Whether the haystack-set diverges from its saved TOML."""
        return self._haystack_dirty

    def _mark_haystack_dirty(self) -> None:
        """Mark the haystack-set as diverged from the saved TOML.

        Set whenever a mutator changes the registry shape or execution
        state. Cleared in ``save_haystack``.

        Consumed by HaystackEditor to show a dirty indicator + save
        icon on the haystack header.
        """
        self._haystack_dirty = True

    def _subscribe_validation(self, entry: GraphEntry) -> None:
        """Subscribe ``_on_entry_validation`` to this entry's graph.

        Does not store the callback for unsubscribe — the entry's lifetime is
        bounded by ``remove_entry``/``on_disable``.
        """
        entry.graph.subscribe_to_validation(
            lambda result, _entry=entry: self._on_entry_validation(_entry, result)  # type: ignore[misc]
        )
