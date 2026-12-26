"""A hot reload of the haystack's state closes the tabs of its graphs in every window (#608).

The old state releases its graphs, so a tab left open on one would show the cards of an empty
graph that refuses every edit. The state tells every window itself, with a ``BroadcastClose`` per
graph, so a window needs no Haystack editor of its own to hear it: while a library is disabled,
its editor can leave a window before its state does. The shell is the studio's real one
(``real_shell.py``); the reload is the one ``LibraryStateContainer`` does for ``CLASS_RELOADED``.
"""

from __future__ import annotations

from typing import Any

import pytest

from haybale_graph_editor.editors.graph_editor import GraphEditor
from haybale_haystack.states.haystack_state import HaystackState
from haywire.core.registry.lifecycle_event import LifeCycleEvent, LifeCycleEventType
from haywire.core.signals import BroadcastClose, Reveal
from haywire.ui.editor.identity import SlotName
from tests.studio.real_shell import binding, tabs_in

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


def _reload_state(studio: Any) -> None:
    """Hot-reload the haystack's state class, as its library's registry announces it."""
    library = studio.library_service.get_library_registry().get_library("haybale-haystack")
    assert library is not None
    key = HaystackState.class_identity.registry_key
    studio.container.on_lifecycle_events(
        [LifeCycleEvent(key, LifeCycleEventType.CLASS_RELOADED, HaystackState, library.identity)]
    )


async def test_a_hot_reload_of_the_state_closes_its_graphs_tabs_in_every_window(
    studio_user, studio, haystack, open_shell
):
    entry = haystack.create_new()
    other_window: list[Any] = []
    studio.new_session().subscribe(BroadcastClose, other_window.append)  # a window with no editor
    await open_shell()
    studio.session.publish(Reveal(editor=GraphEditor, binding_id=entry.binding_id))
    tab = binding(GraphEditor, entry.binding_id)
    assert tab in tabs_in(studio_user, SlotName.EDIT)

    with studio_user:
        _reload_state(studio)

    assert tab not in tabs_in(studio_user, SlotName.EDIT)
    assert [signal.binding_id for signal in other_window] == [entry.binding_id]
