"""Tests for GraphAppState — the binding_id → GraphContainer registry."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

from haybale_graph_editor.states.graph_app_state import GraphAppState
from haywire.core.undo.no_op_history_manager import NoOpHistoryManager


@dataclass
class _Editor:
    graph: object = None
    history_manager: Any = field(default_factory=NoOpHistoryManager)


@dataclass
class _Container:
    binding_id: str
    editor: Any = field(default_factory=_Editor)
    path: Path | None = None
    unsaved: bool = False
    display_name: str = "C"

    def save(self, save_as: Path | None = None) -> str | None:
        return None


def test_get_by_graph_finds_container_by_identity():
    """A container is recoverable by its graph object even after a rekey.

    This backs GraphEditor's stale-binding recovery: a save-as from another
    editor rekeys the container, but the graph survives, so the tab locates
    its new identity via the graph object.
    """
    state = GraphAppState()
    graph = object()
    c = _Container(binding_id="__unsaved_1__", editor=_Editor(graph=graph))
    state.register(cast(Any, c))
    # Simulate a save-as rekey: the owning library updates the container's
    # binding_id and moves the registry key; the graph object is unchanged.
    c.binding_id = "graphs/foo.haywire"
    state.rekey("__unsaved_1__", "graphs/foo.haywire")
    found = state.get_by_graph(cast(Any, graph))
    assert found is c
    assert found is not None
    assert found.binding_id == "graphs/foo.haywire"


def test_rekey_overwrites_existing_destination():
    """If destination key is taken, rekey replaces it.

    Rationale: rekey is called by sources after a save-as where the new
    binding_id has just been claimed by the renaming entry; collisions
    in practice mean stale state and the new claim should win.
    """
    state = GraphAppState()
    c1 = _Container(binding_id="a")
    c2 = _Container(binding_id="b")
    state.register(cast(Any, c1))
    state.register(cast(Any, c2))
    state.rekey("a", "b")
    assert state.get("a") is None
    assert state.get("b") is c1
