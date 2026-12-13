"""GraphEntry — one open graph in a Haystack.

Carries the graph object, its editor, optional file path, dirty flag,
and an optional Interpreter when execution is running.

Moved from haywire-studio's haystack.py during the haybale-haystack
carve-out.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING

from haybale_graph_editor.protocols import GraphContainer
from haybale_haystack.settings.graph_run_settings import GraphRunSettings
from haywire.api import HaywireException
from haywire.api.workbench import get_library_state_container
from haywire.core.execution.compile_result import CompileResult
from haywire.core.execution.interpreter import Interpreter

if TYPE_CHECKING:
    from haybale_haystack.states.haystack_state import HaystackState
    from haywire.api.workbench import BaseGraph as HaywireGraph
    from haywire.core.graph.editor import Editor

logger = logging.getLogger(__name__)


class EntryKind(Enum):
    """What kind of document an entry holds.

    A **graph** is a member of the haystack: it is listed in the haystack TOML,
    reopened when that haystack loads, and can be executed.

    A **macro** is a ``.hwm`` document open for editing beside the haystack. It
    edits, saves and undoes like any graph, but it is not a member: no haystack
    lists it, so it does not reopen on the next launch, and it holds no EVENT
    node to execute. It stays in memory until the user releases it.
    """

    GRAPH = "graph"
    MACRO = "macro"

    def is_haystack_member(self) -> bool:
        """Whether an entry of this kind belongs to the haystack set."""
        return self is EntryKind.GRAPH

    def is_executable(self) -> bool:
        """Whether an entry of this kind can be run."""
        return self is EntryKind.GRAPH


@dataclass
class GraphEntry(GraphContainer):
    """Holds all runtime state for a single open graph.

    Attributes:
        graph:        The BaseGraph instance.
        editor:       Editor wrapping the graph for undo/redo and mutations.
        path:         Absolute Path to the .haywire file, or None for untitled.
        unsaved:      True if the graph has in-memory changes not yet written to disk.
        interpreter:  Per-graph Interpreter instance (created on execution start).
        run_settings: Per-entry run policy (e.g. autorestart). Always present;
                      persisted in the haystack TOML under ``[graphs.run]``.
        kind:         Which category this entry belongs to. See
                      :class:`EntryKind`.
        example_problems: Why the graph, saved as an example of one of the project's
                      libraries, would not work where that library is installed, one
                      line each, as of its last save; empty otherwise.
        last_undo_availability: ``(can_undo, can_redo, undo_redo_count)`` as
                      of the last validation result that changed saved state;
                      ``None`` before the first. Lets the validation handler
                      broadcast only when availability changes, counting an
                      undo or redo in between as a change.
    """

    graph: HaywireGraph
    editor: Editor
    path: Path | None = None
    unsaved: bool = False
    interpreter: Interpreter | None = field(default=None, repr=False)
    haystack: HaystackState | None = field(default=None, repr=False)
    run_settings: GraphRunSettings = field(default_factory=GraphRunSettings)
    kind: EntryKind = EntryKind.GRAPH
    last_undo_availability: tuple[bool, bool, int] | None = field(default=None, repr=False)
    example_problems: list[str] = field(default_factory=list, repr=False)
    _abandoned: list[Interpreter] = field(default_factory=list, init=False, repr=False)
    """Stopped Interpreters whose runner threads are still stuck in a node."""

    @property
    def binding_id(self) -> str:
        """Stable identifier within the Haystack's ``_entries`` dict.

        ``str(path)`` for saved graphs — required, not incidental: the
        workspace snapshot persists this and reads it back to restore tabs on
        the next launch, so it must survive the process.

        For unsaved graphs it is the graph's own transient ``graph_id``. An
        untitled graph has no file, so no restart can restore it regardless —
        which is why a transient value is safe here and only here. Updates
        automatically when :attr:`path` is assigned on save-as or rename.

        Also serves as this entry's key in
        :class:`haybale_graph_editor.states.GraphAppState`.
        """
        return str(self.path) if self.path is not None else self.graph.graph_id

    @property
    def display_name(self) -> str:
        """Human-readable name for UI labels.

        For file-backed entries returns the stem (no extension); for
        untitled entries returns the graph's ``filestem`` (the
        ``"Untitled N"`` placeholder).
        """
        if self.path is not None:
            return self.path.stem
        return getattr(self.graph, "filestem", None) or "Untitled"

    @property
    def is_executing(self) -> bool:
        """True if the interpreter is currently executing."""
        return self.interpreter is not None and self.interpreter.is_executing

    def compile(self) -> CompileResult:
        """Build the Interpreter and assemble the graph, without starting it.

        Assembly runs no node code but ``on_assembly()``
        (``Interpreter.load_graph``), so a compile on its own leaves nothing
        running. An interpreter from an earlier
        compile that was never started is shut down and replaced.

        Returns a failed result for an entry whose :attr:`kind` is not
        executable, naming the reason: a macro document holds no EVENT node, so
        assembly would find nothing to run and the verdict would not say why.
        Also refuses while a previous run of this graph is still stuck in a
        node (its runner was abandoned by a stop).

        Returns:
            ``ok`` when the graph assembled (or is already running), otherwise
            the reason assembly or this entry gave, with no interpreter kept.
            A node whose ``on_assembly()`` reports it not ready, or raises, fails
            the compile with the reason naming that node.
        """
        if not self.kind.is_executable():
            return CompileResult(
                ok=False,
                error=(
                    f"'{self.display_name}' is a macro document, not a graph. Place it in a graph to run it."
                ),
            )

        if self.is_executing:
            return CompileResult(ok=True, error=None)

        self._abandoned = [interp for interp in self._abandoned if interp.has_abandoned_runners()]
        if self._abandoned:
            return CompileResult(
                ok=False,
                error=(
                    f"a previous run of '{self.display_name}' is still stuck in a node; "
                    "wait for it to finish or restart the studio"
                ),
            )

        if self.interpreter is not None:
            # Compiled, never started: no runner or retain, but it holds the graph's execution hold.
            self.interpreter.shutdown()
            self.interpreter = None

        library_state_container = get_library_state_container()
        interpreter = Interpreter(
            library_state_container=library_state_container,
            exception_bail=lambda: self.run_settings.on_exception_bail,
            # Stopping waits for the runner threads, so it cannot run on the runner that bailed.
            on_bail_run=lambda: self.graph._validation.call_soon(self._stop_after_bail),
        )
        try:
            interpreter.load_graph(self.graph)
        except (RuntimeError, HaywireException) as exc:
            logger.warning(f"Compile failed for graph '{self.display_name}': {exc}")
            self.interpreter = None
            return CompileResult(ok=False, error=str(exc))

        self.interpreter = interpreter
        return CompileResult(ok=True, error=None)

    def start(self) -> None:
        """Start the compiled run: each execution group retains its nodes, then BEGIN_PLAY is dispatched.

        A node's first retain calls its ``on_startup()``. Does nothing when
        the entry is not compiled.
        """
        if self.interpreter is None:
            return
        self.interpreter.start_execution()
        logger.info(f"Execution started for graph '{self.display_name}'")

    def start_execution(self) -> CompileResult:
        """Compile then start. Returns the compile verdict."""
        if self.is_executing:
            return CompileResult(ok=True, error=None)
        result = self.compile()
        if result.ok:
            self.start()
        return result

    def _stop_after_bail(self) -> None:
        """Stop the run after a worker exception bailed it, and tell every session's haystack UI."""
        if self.haystack is None:
            self.stop_execution()
            return
        self.haystack.stop_execution(self)
        self.haystack._broadcast_data_mutated()

    def stop_execution(self) -> None:
        """Stop execution and shut down the Interpreter."""
        if not self.is_executing:
            return

        assert self.interpreter is not None
        try:
            self.interpreter.stop_execution()
        except Exception as e:
            logger.warning(f"Error stopping execution on '{self.display_name}': {e}")
        self._retire_interpreter()
        logger.info(f"Execution stopped for graph '{self.display_name}'")

    def _retire_interpreter(self) -> None:
        interpreter, self.interpreter = self.interpreter, None
        if interpreter is not None and interpreter.has_abandoned_runners():
            self._abandoned.append(interpreter)

    def save(self, save_as: Path | None = None) -> str | None:
        """Persist this entry via its owning HaystackState.

        Implements the :class:`GraphContainer` protocol's save method.
        Delegates to ``HaystackState._save_entry`` so haystack-internal
        bookkeeping (signals, dirty flag, GraphAppState rekey) all run.

        Returns the new ``binding_id`` if the save-as renamed the entry,
        else ``None``. Failure is signalled by the entry's ``unsaved``
        flag remaining True (the haystack also returns False internally;
        we coerce to None for the protocol contract).
        """
        if self.haystack is None:
            return None  # detached entry — no place to save to
        result = self.haystack._save_entry(self, save_as=save_as)
        if result is False:
            return None
        return result  # None (no rename) or str (new binding_id)
