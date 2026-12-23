"""A test's studio leaves nothing behind on the worker once it ends (``real_editor.studio_session``).

The session library system outlives every test of the worker. A graph whose nodes still listen to
its node factory, or a card still subscribed to its skin factory, answers every later reload: a
macro registration rebuilt the macro placements of every earlier test (#601). Nothing outside the
test's studio holds a node of its graph or a card, so once the studio has ended both can be collected.
Its states are disabled as a library's disable does it: a thread one of them started stops with it.
"""

from __future__ import annotations

import gc
import threading
import weakref
from typing import Any

import pytest

from haybale_audio.io.devices import DeviceEntry, Kind
from haybale_audio.states.devices_state import WATCH_THREAD, AudioDevicesState
from haybale_graph_editor.editors.graph_canvas.ui_node import UINode
from tests.graph_editor.real_editor import discard_pages, open_graph_editor, studio_session
from tests.ui.user_wait import eventually
from tests.wait import wait_until

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_ADD = "haybale-testing:node:AddFloatProbeNode"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


class _NoDevices:
    """A sound system with no device and no watch of its own: the state's watch checks it on its clock."""

    def entries(self, kind: Kind) -> tuple[list[DeviceEntry], DeviceEntry | None]:
        return [], None

    def watch(self, on_change: Any) -> None:
        return None

    def refresh(self, *, idle: bool = False) -> bool:
        return True


def _watches() -> set[threading.Thread]:
    return {thread for thread in threading.enumerate() if thread.name == WATCH_THREAD}


def _cards(node: str) -> list[UINode]:
    gc.collect()
    return [o for o in gc.get_objects() if isinstance(o, UINode) and o.wrapper.node_id == node]


async def test_an_ended_studio_leaves_its_nodes_and_cards_collectable(studio_user, library_system, tmp_path):
    ending = studio_session(library_system, tmp_path)
    studio = next(ending)
    opened = await open_graph_editor(studio_user, studio, nodes=[_ADD])
    node = opened.nodes[0]
    wrapper: Any = weakref.ref(opened.entry.graph.get_node_wrapper(node))
    assert await eventually(lambda: len(_cards(node)) == 1), "the editor has drawn the card"
    del opened, studio

    discard_pages()
    next(ending, None)

    # A validation the release scheduled holds the graph, and its nodes, until its debounce fires.
    assert await eventually(lambda: gc.collect() >= 0 and wrapper() is None)
    assert _cards(node) == []


def test_an_ended_studio_leaves_no_thread_of_its_states_running(library_system, tmp_path):
    """A device watch left running lists the devices in every later test of the worker.

    A test that fakes ``jack`` meanwhile gets the watch's failure in its error ledger (#610).
    """
    ending = studio_session(library_system, tmp_path)
    studio = next(ending)
    before = _watches()
    devices = studio.container[AudioDevicesState]
    devices.system = _NoDevices
    devices.entries("output")  # the first read starts the watch
    started = _watches() - before
    assert started, "reading the devices starts the device watch"
    del studio, devices

    next(ending, None)

    assert wait_until(lambda: not any(thread.is_alive() for thread in started))
