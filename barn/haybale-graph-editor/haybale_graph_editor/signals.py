"""Signals published by haybale-graph-editor."""

from __future__ import annotations

from dataclasses import dataclass

from haywire.api.workbench import Signal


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
