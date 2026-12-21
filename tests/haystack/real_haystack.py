"""Helpers for the haystack's tests on the real ``HaystackState`` (``conftest.py``'s ``haystack``).

A graph file is written the way the studio writes one, a running graph is a real run of the
test library's probes, and the haystack's broadcasts are what a session receives.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

BEGIN_PLAY = "haybale-testing:node:BeginPlayProbeNode"
CONTROL = "haybale-testing:node:ControlPayloadProbeNode"
ADD = "haybale-testing:node:AddFloatProbeNode"


@dataclass
class Heard:
    """The cross-session signals of the haystack a session received, in order."""

    signals: list[Any] = field(default_factory=list)

    @classmethod
    def listening(cls, session: Any) -> Heard:
        """Record from now on each haystack signal ``session`` receives."""
        from haybale_haystack.signals import HaystackReloaded, HaystackTeardown
        from haywire.core.signals import GraphDataMutated, GraphSaved, GraphUnsavedChanged

        heard = cls()
        for kind in (GraphDataMutated, GraphUnsavedChanged, GraphSaved, HaystackReloaded, HaystackTeardown):
            session.subscribe(kind, heard.signals.append)
        return heard

    def kinds(self) -> list[str]:
        """The class name of each signal received, in order."""
        return [type(signal).__name__ for signal in self.signals]

    def clear(self) -> None:
        self.signals.clear()


def graph_file(path: Path, nodes: Sequence[str] = ()) -> Path:
    """Write a ``.haywire`` file at ``path`` holding one node per registry key in ``nodes``."""
    from haywire.core.graph.base import BaseGraph
    from haywire.core.graph.scheduler import SyncScheduler
    from tests.conftest import make_node

    path.parent.mkdir(parents=True, exist_ok=True)
    graph = BaseGraph(filestem=path.stem, validation_scheduler=SyncScheduler())
    for i, key in enumerate(nodes):
        make_node(graph, key, position=(200.0 * i, 0.0))
    graph.force_validation()
    assert graph.save_to_file(str(path))
    graph.cleanup()
    return path


def make_runnable(entry: Any) -> tuple[str, str]:
    """Add Begin Play wired to a control probe to ``entry``'s graph; return the two node ids.

    The graph then compiles and runs: Begin Play is the event a run starts from.
    """
    begin = entry.editor.create_wrapper(BEGIN_PLAY, position=(0.0, 0.0))
    probe = entry.editor.create_wrapper(CONTROL, position=(300.0, 0.0))
    assert begin is not None
    assert probe is not None
    assert entry.editor.create_edge(begin.node_id, "exec", probe.node_id, "exec_in")
    entry.graph.force_validation()
    return begin.node_id, probe.node_id


def saved(haystack: Any, path: Path, nodes: Sequence[str] = ()) -> Any:
    """A new graph of ``haystack`` holding ``nodes``, saved to ``path``: nothing left to save."""
    entry = haystack.create_new()
    for i, key in enumerate(nodes):
        assert entry.editor.create_wrapper(key, position=(200.0 * i, 0.0)) is not None
    entry.graph.force_validation()
    assert haystack.save_graph(entry, save_as=path)
    assert not entry.unsaved
    return entry


async def open_haystack_editor(user: Any, studio: Any) -> Any:
    """Draw the session's Haystack editor on a page, in its slot; return the element it is drawn in."""
    (panel,) = await open_haystack_editors(user, studio, [studio.session])
    return panel


async def open_haystack_editors(user: Any, studio: Any, sessions: Sequence[Any]) -> list[Any]:
    """Draw a Haystack editor per session of ``sessions``, side by side on one page, as windows show them.

    Each is a tab of a real action slot, which is what redraws an editor when a signal asks for it.
    """
    from nicegui import ui

    from haybale_haystack.editors.haystack_editor import HaystackEditor
    from haywire.ui.app.tab_slot import TabSlot
    from haywire.ui.editor.identity import SlotName
    from haywire.ui.editor.registry import EditorRegistry

    registry = studio.library_service.injector.get(EditorRegistry)
    panels: list[Any] = []
    wrappers: list[Any] = []

    @ui.page("/")
    def _page() -> None:
        with ui.row().classes("w-full h-screen no-wrap gap-0"):
            for session in sessions:
                slot = TabSlot(session, SlotName.ACTION, registry)
                key = HaystackEditor.class_identity.registry_key
                wrappers.append(slot.add_binding(key, HaystackEditor, activate=True))
                with ui.element("div").classes("h-full flex-1") as panel:
                    slot.render(panel)
                panels.append(panel)

    await user.open("/")
    for wrapper in wrappers:
        errors = wrapper.state.get_errors()
        assert not errors, f"the haystack editor failed to draw: {errors}"
    return panels


def flip(user: Any, switch: Any) -> None:
    """Click a setting's switch: the browser reports the new value, which the setting's widget writes."""
    from nicegui.testing.user_interaction import UserInteraction

    UserInteraction(user, {switch}, None).trigger("update:modelValue", not switch.value)


async def deferred_work_done() -> None:
    """Wait until every stop or restart the haystack has deferred so far has run.

    The haystack defers them through the graph's ``LoopScheduler``, which runs its calls in the
    order they were made: one made here runs after all of them. So a test that nothing was
    stopped waits for a point after the stop would have come, not for a length of time.
    """
    from haywire.core.graph.scheduler import LoopScheduler

    done = asyncio.Event()
    LoopScheduler().schedule(0.0, done.set)
    await asyncio.wait_for(done.wait(), 10.0)
