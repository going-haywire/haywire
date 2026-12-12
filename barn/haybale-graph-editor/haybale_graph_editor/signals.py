"""Signals published by haybale-graph-editor."""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

from haywire.api.workbench import EditorCommand, Signal


@dataclass(frozen=True)
class ActiveNodeRedrawn(Signal):
    """The node this session has selected was redrawn. Session-local, payload-free.

    Published after a batch in which the node asked for a redraw (``NodeWrapper.redraw()``,
    or a change of its warnings), unless a user edited one of its values in that batch. A
    panel that shows the selected node lists it in ``redraw_on``, so a widget that reads a
    library's state when it is built shows the current state.

    Example::

        @panel(surface=NodeInspector, redraw_on=(SelectionMoved, GraphDataMutated, ActiveNodeRedrawn))
        class NodeSettingsPanel(BasePanel): ...
    """


@dataclass(frozen=True, kw_only=True)
class SearchNodes(EditorCommand):
    """Open the node search on the focused graph canvas.

    The search opens at the pointer when it is over the canvas, else at the canvas's
    centre, and the node picked lands there. Pressed while a connection is dragged, the
    picked node is wired to it.
    """

    command_id: ClassVar[str] = "search_nodes"
    label: ClassVar[str] = "Search Nodes"
    default_keys: ClassVar[tuple[str, ...]] = ("Shift+A",)
