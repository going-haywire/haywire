"""Every audio node's status is a setting: on the card by default, an outlet on request, never saved.

The pattern Device In and Device Out set (#349); the other audio nodes follow it (#368).
"""

from __future__ import annotations

import importlib
import threading
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from haywire.core.types.enums import PortType
from tests.conftest import make_node

pytestmark = pytest.mark.integration

RATE = 48000
BLOCK = 480


def _block() -> Any:
    block_cls = importlib.import_module("haybale_audio.value").AudioBlock
    return block_cls(np.full((1, BLOCK), 0.1, np.float32), RATE)


def _context(pin: str, payload: Any = None) -> Any:
    # All a worker reads of its context with nothing connected: no subscriber is called.
    return SimpleNamespace(control_pin=pin, trigger=SimpleNamespace(payload=payload))


def _start(node: Any) -> None:
    node.worker(_context("start"))


def _tick(node: Any) -> None:
    node.worker(_context("tick", {"audio": _block()}))


def _start_clip(node: Any) -> None:
    node.worker(_context("start"), clip=_block())


def _push(node: Any) -> None:
    node.worker(_context("push"), clip=_block())


def _add(node: Any) -> None:
    node.worker(_context("add"), audio=_block())


def _start_file(node: Any) -> None:
    node.worker(_context("start"), path="take.wav")  # with no subscriber the file is never opened


def _write(node: Any) -> None:
    node.worker(_context("write"), audio=_block())


def _stop(node: Any) -> None:
    node.worker(_context("stop"))


#: Each node whose status is a setting: its module, class, settings bag, and a run that writes the
#: status with nothing connected.
NODES: list[tuple[str, str, str, Callable[[Any], None]]] = [
    ("audio_clock", "AudioClockNode", "clock", _start),
    ("audio_mixer", "AudioMixerNode", "mixer", _tick),
    ("clip_player", "ClipPlayerNode", "playback", _start_clip),
    ("clip_queue", "ClipQueueNode", "queue", _push),
    ("clip_segmenter", "ClipSegmenterNode", "segmenting", _add),
    ("collect_clip", "CollectClipNode", "collect", _stop),
    ("file_player", "FilePlayerNode", "playback", _start_file),
    ("reblock", "ReblockNode", "reblock", _write),
    ("recorder", "RecorderNode", "recording", _stop),
    ("resample", "ResampleNode", "resample", _write),
]
IDS = [module for module, *_ in NODES]


def _node(graph: Any, module: str, name: str) -> Any:
    cls = getattr(importlib.import_module(f"haybale_audio.nodes.{module}"), name)
    node = make_node(graph, cls.class_identity.registry_key, position=(0, 0)).node
    assert isinstance(node, cls), "an unknown key yields an ErrorNode"
    return node


@pytest.mark.parametrize(("module", "name", "bag", "run"), NODES, ids=IDS)
def test_a_new_node_shows_its_status_on_the_card(graph_with_library_system, module, name, bag, run):
    node = _node(graph_with_library_system, module, name)
    assert node.ports[f"{bag}.status"].port_type is PortType.CONFIG


@pytest.mark.parametrize(("module", "name", "bag", "run"), NODES, ids=IDS)
def test_the_status_can_be_wired_out_of_the_node(graph_with_library_system, module, name, bag, run):
    from haywire.core.node.promotion import demote_setting, promote_setting

    node = _node(graph_with_library_system, module, name)
    demote_setting(node, f"{bag}.status")
    promote_setting(node, bag, "status", PortType.OUTLET)
    port = node.ports[f"{bag}.status"]
    assert port.port_type is PortType.OUTLET

    run(node)
    assert port.get_value() == getattr(node, bag).status != "", "the outlet carries the status"


@pytest.mark.parametrize(("module", "name", "bag", "run"), NODES, ids=IDS)
def test_the_status_is_not_saved(graph_with_library_system, tmp_path, module, name, bag, run):
    graph = graph_with_library_system
    node = _node(graph, module, name)
    getattr(node, bag).status = "Status written before the save"
    path = tmp_path / "saved.haywire"
    assert graph.save_to_file(str(path))
    assert "Status written before the save" not in path.read_text()


class _HeldScheduler:
    """Holds every scheduled call until the test runs them, on the test's thread."""

    def __init__(self) -> None:
        self.pending: list[Callable[[], object]] = []

    def schedule(self, delay_seconds: float, fn: Callable[[], object]) -> _HeldScheduler:
        self.pending.append(fn)
        return self

    def cancel(self) -> None:
        """Nothing held is cancelled: the test runs every call."""

    def run(self) -> None:
        while self.pending:
            self.pending.pop(0)()


@pytest.mark.parametrize(("module", "name", "bag", "run"), NODES, ids=IDS)
def test_a_status_written_on_another_thread_reaches_the_setting_on_the_scheduler(
    own_ambient_di, library_system, module, name, bag, run
):
    """An audio thread never writes the setting: its port and panel row would update there (node canon)."""
    from haywire.core.graph.base import BaseGraph

    scheduler = _HeldScheduler()
    graph = BaseGraph(filestem="Held", validation_scheduler=scheduler)
    node = _node(graph, module, name)
    scheduler.run()
    settings = getattr(node, bag)
    settings.status = "Before the run"

    thread = threading.Thread(target=run, args=(node,))
    thread.start()
    thread.join(timeout=10)
    assert not thread.is_alive()
    assert settings.status == "Before the run", "the write waits for the scheduler"

    scheduler.run()
    assert settings.status != "Before the run"
