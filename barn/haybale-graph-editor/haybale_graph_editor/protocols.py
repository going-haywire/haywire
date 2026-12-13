"""Protocols for the graph editor library.

GraphContainer is the base class a source library must subclass to host a
document in GraphEditor. SubgraphContainer is the editor's own container for a
Group or macro placement open as a level, so stepping inside one needs no
source library at all.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from haywire.core.graph.editor import Editor
    from haywire.core.graph.subgraph import SubgraphDefinition
    from haywire.core.node.factory import NodeFactory


class GraphContainer(ABC):
    """One open graph, ready to be edited by GraphEditor.

    A source library (e.g. haybale-haystack) subclasses this, constructs
    containers and registers them in :class:`GraphAppState`. GraphEditor
    reads containers by binding_id; it never knows which source produced
    one.

    Attributes:
        binding_id: Stable identifier within :class:`GraphAppState`.
            Workspace-persisted (the wrapper's binding_id field). For a
            saved graph this is typically the file path string; for an
            unsaved graph a synthetic token assigned by the source.
        editor: The graph Editor (undo/redo, mutation API).
        path: Absolute filesystem path, or None for unsaved/in-memory.
        unsaved: True when in-memory state differs from disk.
        display_name: Human label for tab and header chrome.

    ``editor`` / ``path`` / ``unsaved`` are annotations, NOT abstract
    properties: a subclass supplies them as plain data (``GraphEntry`` is a
    dataclass, and dataclass fields do not satisfy ``@abstractmethod`` —
    ABC clears ``__abstractmethods__`` on class creation, long before a
    field exists on any instance). ``binding_id`` and ``display_name`` are
    abstract because they are genuinely computed.
    """

    editor: Editor
    path: Path | None
    unsaved: bool

    @property
    @abstractmethod
    def binding_id(self) -> str: ...

    @property
    @abstractmethod
    def display_name(self) -> str: ...

    @abstractmethod
    def save(self, save_as: Path | None = None) -> str | None:
        """Persist the container.

        Args:
            save_as: When provided and different from ``self.path``,
                this is a save-as: the container's identity changes.

        Returns:
            New ``binding_id`` if the save renamed/rekeyed the container
            (typically only on save-as). ``None`` otherwise — including
            when the save failed; callers detect failure via the
            unchanged ``unsaved`` flag or surface dialog.
        """
        ...


class SubgraphContainer:
    """One Subgraph, open in the editor as a level of the document holding it.

    The editor builds these itself when the user enters a Group or a macro
    placement; no source library is involved, and none is registered in
    :class:`GraphAppState`. A Subgraph belongs to its host's file: ``path`` is
    the host's, and the editor records on the host's undo history, so Ctrl+Z
    reaches the whole file at any depth. Saving and the unsaved state are the
    document's (see :class:`GraphContainer`).

    Example::

        container = SubgraphContainer(host, definition, node_factory)
        key = level_key_for(container)
        if key not in self._levels:
            self._levels[key] = self._new_level(context, key, container)
    """

    editor: Editor

    def __init__(
        self,
        host: GraphContainer | SubgraphContainer,
        definition: SubgraphDefinition,
        node_factory: NodeFactory,
    ):
        """Open ``definition`` for editing, recording on ``host``'s undo history.

        Args:
            host: The container whose graph holds this Subgraph: the document, or
                another ``SubgraphContainer`` for a nested one.
            definition: The Subgraph to edit.
            node_factory: Factory for this Subgraph's editor.
        """
        from haywire.core.graph.editor import Editor

        self.host = host
        self.definition = definition
        # The host's history: an edit inside a Group is an edit to the file
        # holding it, and undoes in order with the rest.
        self.editor = Editor(definition, node_factory, history_manager=host.editor.history_manager)

    @property
    def display_name(self) -> str:
        """The Subgraph's label, shown on its level's tab."""
        return self.definition.label

    @property
    def path(self) -> Path | None:
        """The host's path: a Subgraph has no file of its own."""
        return self.host.path
