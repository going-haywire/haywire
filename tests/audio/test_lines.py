"""Lines: one stream per device and direction, shared, counted, kept for the grace period, and
followed when the device goes away and comes back; on fake sound systems.
"""

from __future__ import annotations

import asyncio
import importlib
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import numpy as np
import pytest

from haybale_audio.io.device import DEFAULT_DEVICE, DeviceInput, DeviceOutput, own_lines
from haybale_audio.io.lines import DeviceAbsent, Lines
from haybale_audio.manager import badge as badge_module
from haybale_audio.manager.device_list import AudioDevice, DeviceListError, load_devices, save_devices
from haybale_audio.states.devices_state import AudioDevicesState
from haybale_audio.value import AudioBlock
from haywire.api import Refusal
from tests.audio.test_audio_devices_state import BUILT_IN, HEADSET, FakeSystem
from tests.audio.test_device_in import FakeInputBackend
from tests.audio.test_device_out import FakeBackend
from tests.conftest import make_node
from tests.wait import wait_until

pytestmark = pytest.mark.unit


def _block(value: float, channels: int = 1, frames: int = 256, rate: int = 48000) -> AudioBlock:
    return AudioBlock(np.full((channels, frames), value, dtype=np.float32), rate)


class _Plugged(FakeSystem):
    """A fake system whose backends refuse a device it does not list, as JACK's do."""

    def __init__(self, *devices: str) -> None:
        super().__init__(*devices)
        system = self

        class _Out(FakeBackend):
            def device_info(self, device: str | int | None) -> tuple[int, int]:
                if device not in system.devices:
                    raise Refusal(f"Cannot open the output device '{device}': no such device.")
                return super().device_info(device)

        class _In(FakeInputBackend):
            def device_info(self, device: str | int | None) -> tuple[int, int]:
                if device not in system.devices:
                    raise Refusal(f"Cannot open the input device '{device}': no such device.")
                return super().device_info(device)

        self.out_backend: FakeBackend = _Out()
        self.in_backend: FakeInputBackend = _In()
        self.output = self.out_backend
        self.input = self.in_backend


@pytest.fixture
def system() -> _Plugged:
    return _Plugged(BUILT_IN, HEADSET)


@pytest.fixture
def state(tmp_path: Path, system: _Plugged, monkeypatch: pytest.MonkeyPatch):
    """A state without its watch thread; Lines close at once unless a test sets ``grace_s``."""
    state = AudioDevicesState()
    state.system = lambda: system
    state.watch_s = lambda: 60.0
    state.grace_s = lambda: 0.0
    state.list_path = lambda: tmp_path / "audio-devices.toml"
    monkeypatch.setattr(state, "_start_watch", lambda: None)
    yield state
    state.on_disable()


@pytest.fixture
def app_state(state: AudioDevicesState, monkeypatch: pytest.MonkeyPatch) -> AudioDevicesState:
    """Make ``state`` the app's: what the nodes, their menus and their badges find."""
    container = SimpleNamespace(get=lambda cls: state if cls is AudioDevicesState else None)
    monkeypatch.setattr(badge_module, "get_library_state_container", lambda: container)
    return state


def _context(pin: str) -> MagicMock:
    ctx = MagicMock()
    ctx.control_pin = pin
    return ctx


# -- one Line, several users ------------------------------------------------------------------


def test_two_device_outs_on_one_device_play_their_sum_on_one_stream():
    backend = FakeBackend()
    lines = own_lines(output_backend=backend)
    first = DeviceOutput(lines=lines)
    second = DeviceOutput(lines=lines)
    while not (first.playing and second.playing):  # the least latency, with the resampler's delay
        first.write(_block(0.25))
        second.write(_block(0.5))
    stream = backend.stream
    assert first.line is second.line, "one Line"
    assert backend.stream is stream, "opened once"
    assert stream is not None
    line = first.line
    assert line is not None
    mixed = stream.period(256)
    assert mixed.shape == (256, 2)
    assert np.allclose(mixed[-8:], 0.75, atol=0.1), "each user's mono block on both channels, summed"
    for _ in range(2):
        second.write(_block(0.5))
    first.close()
    assert np.allclose(stream.period(128), 0.5, atol=0.1), "the other user plays on"
    second.close()
    assert line.closed, "no grace period: the last user closes it"


def test_a_ring_that_runs_dry_adds_silence_while_the_others_play_on(monkeypatch):
    monkeypatch.setattr(importlib.import_module("haybale_audio.io.device"), "START_SECONDS", 0.0)
    backend = FakeBackend()
    lines = own_lines(output_backend=backend)
    first = DeviceOutput(lines=lines)
    second = DeviceOutput(lines=lines)
    while not (first.playing and second.playing):
        first.write(_block(0.25))
        second.write(_block(0.5))
    stream = backend.stream
    assert stream is not None
    for _ in range(8):  # periods of one block: the first ring runs dry, the second does not
        second.write(_block(0.5))
        mixed = stream.period(256)
    assert np.allclose(mixed[-8:], 0.5, atol=0.1)
    assert first.line is not None
    first.line._look_at_users()
    assert first.late == 1, "the dropout is counted on its own Device Out"
    assert second.late == 0
    first.close()
    second.close()


def test_the_input_callback_copies_a_block_once_for_every_user(monkeypatch):
    backend = FakeInputBackend(channels=4)
    lines = own_lines(input_backend=backend)
    whole = DeviceInput(lines=lines)
    pair = DeviceInput(lines=lines, channels=(2, 3), sample_rate=16000, block_size=64)
    whole.open()
    pair.open()
    assert whole.line is pair.line, "one Line"
    stream = backend.stream
    assert stream is not None
    shared: list[Any] = []
    put = DeviceInput.put

    def spy(self: DeviceInput, data: np.ndarray) -> None:
        shared.append(data)
        put(self, data)

    monkeypatch.setattr(DeviceInput, "put", spy)
    data = np.tile(np.arange(4, dtype=np.float32), (256, 1))
    stream.callback(data, False, 0)
    assert len(shared) == 2
    assert shared[0] is shared[1], "one copy, handed to both"
    assert shared[0] is not data, "a copy: the device reuses its buffer"
    block = whole.read()
    assert block is not None
    assert (block.channels, block.sample_rate) == (4, 48000)
    for _ in range(3):
        stream.callback(data, False, 0)
    converted = pair.read()
    assert converted is not None
    assert (converted.channels, converted.sample_rate, converted.frames) == (2, 16000, 64)
    assert np.allclose(converted.data[:, -1], [2, 3], atol=0.05), "its own channels, converted"
    whole.close()
    pair.close()
    assert stream.state == "closed"


# -- the grace period -----------------------------------------------------------------------


def test_a_line_stays_open_for_the_grace_period_after_its_last_user():
    backend = FakeBackend()
    lines = Lines(lambda: backend, FakeInputBackend, grace_s=lambda: 0.3)
    out = DeviceOutput(lines=lines)
    out.write(_block(0.1))
    stream = backend.stream
    assert stream is not None
    out.close()
    assert stream.state == "stopped", "stopped at once, and kept for the grace period"
    assert lines.open_lines() != []
    out.write(_block(0.1))
    assert backend.stream is stream, "a user within the grace period takes the same stream"
    assert stream.state == "started", "and starts it again"
    out.close()
    assert wait_until(lambda: stream.state == "closed", timeout_s=5), "closed once the grace period is over"
    assert lines.open_lines() == []
    out.write(_block(0.1))
    assert backend.stream is not stream, "a closed Line never opens again: a new one does"
    out.close()


def test_a_graph_restarted_within_the_grace_period_keeps_the_device_open(
    graph_with_library_system, app_state, system
) -> None:
    app_state.grace_s = lambda: 30.0
    mod = importlib.import_module("haybale_audio.nodes.device_out")
    node: Any = make_node(graph_with_library_system, mod.DeviceOutNode.class_identity.registry_key).node
    node.worker(_context("write"), audio=_block(0.1))
    stream = system.out_backend.stream
    assert stream is not None
    node.on_shutdown(_context("shutdown"))
    assert stream.state == "stopped", "open, but it plays nothing"
    assert app_state.health(DEFAULT_DEVICE, "output").state == "closed", "not in use"
    node.worker(_context("write"), audio=_block(0.1))
    assert system.out_backend.stream is stream
    assert stream.state == "started"
    assert app_state.health(DEFAULT_DEVICE, "output").state == "working"
    node.on_shutdown(_context("shutdown"))


def test_a_paused_output_line_is_not_silent_and_plays_again_for_its_next_user(monkeypatch):
    monkeypatch.setattr(importlib.import_module("haybale_audio.io.lines"), "NO_AUDIO_SECONDS", 0.2)
    monkeypatch.setattr(importlib.import_module("haybale_audio.io.lines"), "WATCH_SECONDS", 0.01)
    backend = FakeBackend()
    lines = Lines(lambda: backend, FakeInputBackend, grace_s=lambda: 30.0)
    out = DeviceOutput(lines=lines)
    out.write(_block(0.1))
    line = out.line
    stream = backend.stream
    assert line is not None
    assert stream is not None
    out.close()
    assert stream.state == "stopped"
    time.sleep(0.4)  # and no period played
    assert not line.silent, "a paused device takes nothing on purpose"
    while not out.playing:
        out.write(_block(0.5))
    assert out.line is line
    assert stream.state == "started"
    assert np.allclose(stream.period(256)[-8:], 0.5, atol=0.1), "it plays again"
    out.close()
    line.close()


def test_a_paused_input_line_is_not_silent_and_records_again_for_its_next_user(monkeypatch):
    monkeypatch.setattr(importlib.import_module("haybale_audio.io.lines"), "NO_AUDIO_SECONDS", 0.2)
    backend = FakeInputBackend()
    lines = Lines(FakeBackend, lambda: backend, grace_s=lambda: 30.0)
    device = DeviceInput(lines=lines)
    device.open()
    line = device.line
    stream = backend.stream
    assert line is not None
    assert stream is not None
    device.close()
    assert stream.state == "stopped"
    time.sleep(0.4)
    assert not line.silent, "a paused device delivers nothing on purpose"
    device.open()
    assert device.line is line
    assert stream.state == "started"
    stream.feed(0.5)
    assert device.read() is not None
    device.close()
    line.close()


def test_a_stream_that_does_not_start_again_closes_its_line_for_a_new_one():
    backend = FakeBackend()
    lines = Lines(lambda: backend, FakeInputBackend, grace_s=lambda: 30.0)
    out = DeviceOutput(lines=lines)
    out.write(_block(0.1))
    first, stream = out.line, backend.stream
    assert first is not None
    assert stream is not None
    out.close()

    def gone() -> None:
        raise RuntimeError("the device went away")

    stream.start = gone  # type: ignore[method-assign]
    out.write(_block(0.1))
    assert first.closed
    assert stream.state == "closed"
    assert out.line is not None
    assert out.line is not first, "the user took a new Line"
    assert backend.stream is not stream
    out.close()


# -- health ---------------------------------------------------------------------------------


def test_an_open_device_is_working_and_silent_once_it_delivers_nothing(state, system, monkeypatch):
    monkeypatch.setattr(importlib.import_module("haybale_audio.io.lines"), "NO_AUDIO_SECONDS", 0.2)
    monkeypatch.setattr("sys.platform", "linux")
    state.save_device(AudioDevice("Headset", input=HEADSET))
    heard: list[str] = []
    state.watch_health(lambda: heard.append(state.health("Headset", "input").state))
    assert state.health("Headset", "input").state == "closed"
    device = DeviceInput(lines=state.lines, resolve=lambda: state.resolve("Headset", "input"))
    device.open()
    assert state.health("Headset", "input").state == "working"
    assert heard[-1] == "working", "opening is a change"
    assert wait_until(lambda: state.health("Headset", "input").state == "silent")
    assert wait_until(lambda: "revive failed" in state.health("Headset", "input").reason)
    health = state.health("Headset", "input")
    assert ": silent, revive failed: this sound system cannot revive. " in health.reason
    assert "pactl suspend-source <name> 1, then 0" in health.reason
    assert not health.healthy
    assert state.unhealthy(), "the editor's dot"
    # Delivering on every look: one block makes the Line work for only NO_AUDIO_SECONDS (0.2 s here),
    # a window a loaded runner can miss between two looks.
    assert wait_until(
        lambda: (system.in_backend.stream.feed(0.1), state.health("Headset", "input").state == "working")[1]
    )
    device.close()
    assert state.health("Headset", "input").state == "closed"
    assert heard[-1] == "closed"


def test_system_default_shares_the_line_of_the_device_it_opens(state, system):
    state.save_device(AudioDevice("Speakers", output=BUILT_IN))
    lines = state.lines
    by_default = DeviceOutput(lines=lines, resolve=lambda: state.resolve(DEFAULT_DEVICE, "output"))
    by_name = DeviceOutput(lines=lines, resolve=lambda: state.resolve("Speakers", "output"))
    by_default.write(_block(0.1))
    stream = system.out_backend.stream
    by_name.write(_block(0.1))
    assert by_default.line is by_name.line
    assert system.out_backend.stream is stream
    assert state.health("Speakers", "output").state == "working"
    assert state.health(DEFAULT_DEVICE, "output").state == "working"
    by_default.close()
    by_name.close()


def test_a_device_not_plugged_in_is_absent_and_one_not_added_is_refused(state):
    state.save_device(AudioDevice("Away", input="Gone Mic"))
    with pytest.raises(DeviceAbsent, match="Gone Mic is not plugged in"):
        state.resolve("Away", "input")
    with pytest.raises(Refusal, match="is not added on this machine") as refused:
        state.resolve("Desk mic", "input")
    assert not isinstance(refused.value, DeviceAbsent), "a device not added does not come back by itself"


# -- carrying on while a graph runs ---------------------------------------------------------


def _subscribed(node: Any) -> None:
    cb = importlib.import_module("haybale_audio.types.callback").AUDIO_CALLBACK
    node.value = lambda port_id: {"edge": cb(name="listener")} if port_id == "callbacks" else None


def _unplug(state: AudioDevicesState, system: _Plugged, name: str) -> None:
    """The device goes: its streams end (JACK tells them first), then the watch lists it gone."""
    for backend in (system.out_backend, system.in_backend):
        if backend.stream is not None:
            backend.stream.failure = "the device went away (was it unplugged?)"
    system.unplug(name)
    state.refresh()


@pytest.mark.integration
def test_device_in_carries_on_when_its_device_comes_back(graph_with_library_system, app_state, system):
    app_state.save_device(AudioDevice("Headset", input=HEADSET))
    mod = importlib.import_module("haybale_audio.nodes.device_in")
    node: Any = make_node(graph_with_library_system, mod.DeviceInNode.class_identity.registry_key).node
    node.recording.device = "Headset"
    _subscribed(node)
    ctx = _context("start")
    assert node.worker(ctx) == "started"
    stream = system.in_backend.stream
    assert stream is not None
    stream.feed(0.1)
    assert wait_until(lambda: ctx.emit_callback.call_count == 1)

    _unplug(app_state, system, HEADSET)
    assert wait_until(lambda: stream.state == "closed")
    assert wait_until(
        lambda: node.ports["recording.status"].get_value().startswith("Waiting for the device: ")
    )
    assert app_state.health("Headset", "input").state == "not plugged in"
    assert [w.message for w in node.wrapper.state.warnings] == [f"{HEADSET} is not plugged in"]
    assert node.hb_pump is not None
    assert node.hb_pump.running, "the run goes on"

    system.plug(HEADSET)
    app_state.refresh()  # the watch lists it again: a change, which the waiting node acts on
    assert wait_until(lambda: system.in_backend.stream is not stream), "the device is taken again"
    assert node.wrapper.state.warnings == []
    assert wait_until(lambda: node.hb_input.running), "counted on the new Line: its blocks reach it"
    system.in_backend.stream.feed(0.4)
    assert wait_until(lambda: ctx.emit_callback.call_count == 2)
    assert round(float(ctx.emit_callback.call_args.kwargs["payload"]["audio"].data[0, 0]), 1) == 0.4
    assert app_state.health("Headset", "input").state == "working"
    node.worker(_context("stop"))


@pytest.mark.integration
def test_device_out_drops_while_its_device_is_away_and_plays_once_it_is_back(
    graph_with_library_system, app_state, system, monkeypatch
):
    monkeypatch.setattr(importlib.import_module("haybale_audio.io.device"), "MIN_RETRY_SECONDS", 0.0)
    app_state.save_device(AudioDevice("Headset", output=HEADSET))
    mod = importlib.import_module("haybale_audio.nodes.device_out")
    node: Any = make_node(graph_with_library_system, mod.DeviceOutNode.class_identity.registry_key).node
    node.output.device = "Headset"
    write = _context("write")
    assert node.worker(write, audio=_block(0.1)) == "next"
    stream = system.out_backend.stream
    assert stream is not None

    _unplug(app_state, system, HEADSET)
    assert wait_until(lambda: stream.state == "closed")
    node.hb_status_at = 0.0
    assert node.worker(write, audio=_block(0.1)) == "next", "the run goes on"
    assert node.ports["output.status"].get_value() == f"Waiting for the device: {HEADSET} is not plugged in."
    assert node.hb_output.dropped == 1, "counted, not shown"

    system.plug(HEADSET)
    app_state.refresh()
    assert node.worker(write, audio=_block(0.1)) == "next"
    assert system.out_backend.stream is not stream, "taken again at the first block after the change"
    assert node.hb_output.waiting is None
    node.worker(_context("stop"))


@pytest.mark.integration
def test_a_device_not_plugged_in_when_the_graph_starts_is_waited_for(
    graph_with_library_system, app_state, system
):
    app_state.save_device(AudioDevice("Headset", input=HEADSET))
    system.unplug(HEADSET)
    app_state.refresh()
    mod = importlib.import_module("haybale_audio.nodes.device_in")
    node: Any = make_node(graph_with_library_system, mod.DeviceInNode.class_identity.registry_key).node
    node.recording.device = "Headset"
    _subscribed(node)
    assert node.worker(_context("start")) == "started", "not an error: it waits"
    assert (
        node.ports["recording.status"].get_value() == f"Waiting for the device: {HEADSET} is not plugged in."
    )
    system.plug(HEADSET)
    app_state.refresh()
    assert wait_until(lambda: system.in_backend.stream is not None)
    node.worker(_context("stop"))


# -- PortAudio's check -------------------------------------------------------------------------


def test_without_a_watch_the_devices_are_read_again_only_while_no_line_is_open(tmp_path: Path):
    system = _Plugged(BUILT_IN)
    system.can_watch = False
    state = AudioDevicesState()
    state.system = lambda: system
    state.watch_s = lambda: 0.05
    state.grace_s = lambda: 0.0
    state.list_path = lambda: tmp_path / "audio-devices.toml"
    state.reads_again = True  # macOS and Windows
    try:
        state.entries("output")  # starts the watch
        assert wait_until(lambda: len(system.restarts) >= 2)
        assert all(system.restarts), "the state knows no stream is open: no look for one"
        out = DeviceOutput(lines=state.lines, resolve=lambda: state.resolve(DEFAULT_DEVICE, "output"))
        out.write(_block(0.1))
        time.sleep(0.1)  # a check under way when the Line opened may still restart
        count = len(system.restarts)
        time.sleep(0.3)
        assert len(system.restarts) == count, "never while a Line is open"
        out.close()
        assert wait_until(lambda: len(system.restarts) > count), "again once it closed"
    finally:
        state.on_disable()


def test_on_linux_portaudio_is_never_restarted_by_the_watch(tmp_path: Path, monkeypatch):
    """Restarting PortAudio aborts the process once a JACK server it reached is gone."""
    monkeypatch.setattr("sys.platform", "linux")
    system = _Plugged(BUILT_IN)
    system.can_watch = False
    state = AudioDevicesState()
    state.system = lambda: system
    state.watch_s = lambda: 0.05
    state.list_path = lambda: tmp_path / "audio-devices.toml"
    try:
        assert not state.reads_again
        state.entries("output")
        before = system.listed
        assert wait_until(lambda: system.listed > before + 2), "the devices are listed at every check"
        assert system.restarts == []
    finally:
        state.on_disable()


def test_a_disabled_state_opens_no_line(state):
    out = DeviceOutput(lines=state.lines, resolve=lambda: state.resolve(DEFAULT_DEVICE, "output"))
    out.write(_block(0.1))
    line = out.line
    state.on_disable()
    assert line is not None
    assert line.closed
    out.close()
    out.write(_block(0.1))
    assert not out.running
    assert out.waiting is not None
    assert out.waiting.startswith("The audio devices are closed")


# -- the Minimum latency, the device's ------------------------------------------------------------


def test_the_minimum_latency_is_kept_with_the_device(tmp_path: Path):
    path = tmp_path / "audio-devices.toml"
    save_devices(
        path, [AudioDevice("Speakers", output=BUILT_IN, buffer_ms=120), AudioDevice("Mic", input=HEADSET)]
    )
    devices = load_devices(path)
    assert devices["Speakers"].buffer_ms == 120
    assert devices["Mic"].buffer_ms is None
    assert "buffer_ms" not in path.read_text().split("[devices.Mic]")[1]
    path.write_text('[devices.Speakers]\noutput = "x"\nbuffer_ms = 5000\n')
    with pytest.raises(DeviceListError, match="buffer_ms"):
        load_devices(path)


def test_the_minimum_latency_of_system_default_and_of_a_device_that_names_none_is_50_ms(state):
    state.save_device(AudioDevice("Speakers", output=BUILT_IN))
    state.save_device(AudioDevice("Fast", output=HEADSET, buffer_ms=0))
    assert state.device_buffer_s(DEFAULT_DEVICE) == pytest.approx(0.05)
    assert state.device_buffer_s("Speakers") == pytest.approx(0.05)
    assert state.device_buffer_s("Fast") is None, "0: as little as the device allows"
    with pytest.raises(Refusal, match="Minimum latency"):
        state.save_device(AudioDevice("Slow", output=HEADSET, buffer_ms=2000))


def test_system_default_is_an_entry_whose_minimum_latency_alone_can_change(state, tmp_path: Path):
    path = tmp_path / "audio-devices.toml"
    assert list(state.devices()) == [DEFAULT_DEVICE], "always there, never written until changed"
    assert not path.exists()
    state.save_device(AudioDevice(DEFAULT_DEVICE, buffer_ms=150), replaces=DEFAULT_DEVICE)
    assert state.device_buffer_s(DEFAULT_DEVICE) == pytest.approx(0.15)
    assert path.read_text().strip() == '[devices."System default"]\nbuffer_ms = 150'
    for refused in (
        AudioDevice(DEFAULT_DEVICE, output=BUILT_IN),
        AudioDevice("Renamed", buffer_ms=150),
    ):
        with pytest.raises(Refusal, match="only its Minimum latency can change"):
            state.save_device(refused, replaces=DEFAULT_DEVICE)
    with pytest.raises(Refusal, match="cannot be removed"):
        state.delete_device(DEFAULT_DEVICE)
    state.save_device(AudioDevice(DEFAULT_DEVICE), replaces=DEFAULT_DEVICE)
    assert "System default" not in path.read_text(), "back to its built-in self: not written"
    assert state.menu("output")[DEFAULT_DEVICE].startswith(DEFAULT_DEVICE), "still the menu's first entry"


def test_a_device_list_giving_system_default_a_side_cannot_be_read(tmp_path: Path):
    path = tmp_path / "audio-devices.toml"
    path.write_text('[devices."System default"]\noutput = "x"\n')
    with pytest.raises(DeviceListError, match="built in"):
        load_devices(path)


@pytest.mark.integration
def test_device_out_on_system_default_opens_with_its_minimum_latency(
    graph_with_library_system, app_state, system
):
    app_state.save_device(AudioDevice(DEFAULT_DEVICE, buffer_ms=80), replaces=DEFAULT_DEVICE)
    mod = importlib.import_module("haybale_audio.nodes.device_out")
    node: Any = make_node(graph_with_library_system, mod.DeviceOutNode.class_identity.registry_key).node
    node.worker(_context("write"), audio=_block(0.1))
    assert system.out_backend.latency == pytest.approx(0.08)
    node.worker(_context("stop"))


@pytest.mark.integration
def test_a_graph_saved_with_a_buffer_or_a_prefill_on_the_node_loads_without_them(graph_with_library_system):
    """Saved before the Device Buffer moved to the device, or Prefill merged into it: skipped (#323)."""
    from haywire.core.graph.base import BaseGraph
    from haywire.core.graph.scheduler import SyncScheduler

    mod = importlib.import_module("haybale_audio.nodes.device_out")
    node: Any = make_node(graph_with_library_system, mod.DeviceOutNode.class_identity.registry_key).node
    node.output.device = "Speakers"
    data = graph_with_library_system.to_dict()
    (saved,) = [n for n in data["nodes"].values() if n["registry_key"].endswith("DeviceOutNode")]
    for stale, value in (("buffer_ms", 120), ("prefill", 12)):
        saved["node_data"]["settings"]["output"]["values"][stale] = value
        saved["node_data"]["settings"]["output"]["promoted"][stale] = {"direction": "inlet"}

    graph = BaseGraph(filestem="Saved before", validation_scheduler=SyncScheduler())
    assert graph.load_from_dict(data)
    (wrapper,) = graph.get_node_wrappers_by_type(mod.DeviceOutNode.class_identity.registry_key)
    loaded: Any = wrapper.node
    assert str(loaded.output.device) == "Speakers", "the node's other settings load"
    for stale in ("buffer_ms", "prefill"):
        assert not hasattr(type(loaded.output), stale)
        assert stale not in loaded.ports


@pytest.mark.integration
def test_a_minimum_latency_changed_in_audio_devices_applies_while_it_plays(
    graph_with_library_system, app_state, system
):
    mod = importlib.import_module("haybale_audio.nodes.device_out")
    node: Any = make_node(graph_with_library_system, mod.DeviceOutNode.class_identity.registry_key).node
    node.worker(_context("write"), audio=_block(0.1))
    assert node.hb_output.latency == pytest.approx(0.05), "the default"
    app_state.save_device(AudioDevice(DEFAULT_DEVICE, buffer_ms=120), replaces=DEFAULT_DEVICE)
    node.hb_status_at = 0.0  # the next status report is due
    node.worker(_context("write"), audio=_block(0.1))
    assert node.hb_output.latency == pytest.approx(0.12)
    out = node.hb_output
    assert out.line is not None
    assert out.target_frames == round((0.12 - out.line.device_latency) * out.sample_rate), (
        "less the device's own"
    )
    node.worker(_context("stop"))


# -- one device both ways: the input stopped by the output's open (#343) ------------------------


class _Collect:
    """An input user that counts the blocks it is handed."""

    def __init__(self) -> None:
        self.blocks = 0

    def put(self, data: np.ndarray) -> None:
        self.blocks += 1


class _Quiet:
    """An output user that plays nothing."""

    def look(self) -> int:
        return 0


class _Device:
    """A fake device both ways whose input streams deliver every 5 ms on a thread, as Core Audio
    would; ``stops_input`` makes an output's open stop the input stream that runs (AUHAL -50).
    """

    def __init__(self, stops_input: bool) -> None:
        self.input = FakeInputBackend()
        self.output = FakeBackend()
        self.dead: set[int] = set()
        self.opened_inputs = 0
        device = self
        open_input, open_output = self.input.open, self.output.open

        def opening_input(*args: Any, **kwargs: Any) -> Any:
            device.opened_inputs += 1
            return open_input(*args, **kwargs)

        def opening_output(*args: Any, **kwargs: Any) -> Any:
            if stops_input and device.input.stream is not None:
                device.dead.add(id(device.input.stream))
            return open_output(*args, **kwargs)

        self.input.open = opening_input  # type: ignore[method-assign]
        self.output.open = opening_output  # type: ignore[method-assign]
        self.lines = own_lines(output_backend=self.output, input_backend=self.input)
        self._done = threading.Event()
        self._thread = threading.Thread(target=self._deliver, daemon=True)
        self._thread.start()

    def _deliver(self) -> None:
        while not self._done.wait(0.005):
            stream = self.input.stream
            if stream is not None and stream.state == "started" and id(stream) not in self.dead:
                stream.feed(0.1)

    def close(self) -> None:
        self._done.set()
        self._thread.join(timeout=2.0)
        self.lines.close_all()


@pytest.fixture
def stopping_device():
    device = _Device(stops_input=True)
    yield device
    device.close()


def test_an_input_the_output_s_open_stops_is_opened_again_for_the_same_users(stopping_device) -> None:
    device = stopping_device
    user = _Collect()
    line = device.lines.take_input(HEADSET, user)
    assert wait_until(lambda: user.blocks > 10)
    first = device.input.stream
    device.lines.take_output(HEADSET, _Quiet())
    assert wait_until(lambda: device.input.stream is not first), "opened again"
    assert first is not None
    assert first.state == "closed"
    blocks = user.blocks
    assert wait_until(lambda: user.blocks > blocks + 10), "the same user gets the new stream's blocks"
    assert device.lines.get("input", HEADSET) is line, "the same Line"
    assert line.gaps == 1
    assert line.missed_frames >= 0.2 * line.sample_rate, "the gap counts as missed input"
    assert not line.silent


def test_an_input_that_goes_on_delivering_is_not_opened_again() -> None:
    device = _Device(stops_input=False)
    try:
        user = _Collect()
        line = device.lines.take_input(HEADSET, user)
        assert wait_until(lambda: user.blocks > 10)
        device.lines.take_output(HEADSET, _Quiet())
        time.sleep(1.2)  # past the watch
        assert device.opened_inputs == 1
        assert line.gaps == 0
    finally:
        device.close()


def test_only_an_output_on_the_same_device_starts_the_watch(stopping_device) -> None:
    device = stopping_device
    user = _Collect()
    device.lines.take_input(HEADSET, user)
    assert wait_until(lambda: user.blocks > 10)
    device.dead.add(id(device.input.stream))  # stops by itself, with no output on its device
    device.lines.take_output(BUILT_IN, _Quiet())
    time.sleep(1.2)
    assert device.opened_inputs == 1, "left to the silent Line's revive"


def test_an_input_that_does_not_open_again_closes_its_line(stopping_device) -> None:
    device = stopping_device
    user = _Collect()
    line = device.lines.take_input(HEADSET, user)
    assert wait_until(lambda: user.blocks > 10)

    def refuse(*args: Any, **kwargs: Any) -> Any:
        raise Refusal("Cannot open the input device: cannot do in current context.")

    device.input.open = refuse
    device.lines.take_output(HEADSET, _Quiet())
    assert wait_until(lambda: line.closed)
    assert "did not open again" in line.lost_text


# -- what the nodes show and report ------------------------------------------------------------


def _status_tool(state: AudioDevicesState, detail: bool = False) -> dict[str, Any]:
    tool = importlib.import_module("haybale_audio.farmhands.audio_status").AudioStatusTool()
    ctx: Any = SimpleNamespace(state=lambda cls: state)
    return asyncio.run(tool.run(ctx, detail=detail))


@pytest.mark.integration
def test_device_out_shows_its_dropout_hint_on_its_badge_and_logs_the_burst(
    graph_with_library_system, app_state, system, monkeypatch, caplog
):
    from haybale_audio.manager.dropouts import DEVICE_DRY, DropoutWatch

    app_state.save_device(AudioDevice("Headset", output=HEADSET))
    mod = importlib.import_module("haybale_audio.nodes.device_out")
    node: Any = make_node(graph_with_library_system, mod.DeviceOutNode.class_identity.registry_key).node
    node.output.device = "Headset"
    late = [0]
    monkeypatch.setattr(mod, "output_dropouts", lambda out: {DEVICE_DRY: late[0]})
    clock = [0.0]
    node.hb_dropouts = DropoutWatch(clock=lambda: clock[0], what=lambda: "Device Out 'Headset'")
    write = _context("write")
    caplog.set_level("WARNING", logger="haybale_audio.manager.dropouts")

    assert node.worker(write, audio=_block(0.1)) == "next"
    assert node.wrapper.state.warnings == []
    late[0] = 1
    node.hb_status_at = 0.0
    node.worker(write, audio=_block(0.1))
    assert node.wrapper.state.warnings == [], "a single one"
    assert "Device Out 'Headset': a single dropout (late), not shown (late 1)" in caplog.text
    late[0] = 2
    node.hb_status_at = 0.0
    node.worker(write, audio=_block(0.1))
    assert [w.message for w in node.wrapper.state.warnings] == [DEVICE_DRY.hint]
    assert "Device Out 'Headset': dropouts start." in caplog.text

    clock[0] += 10.0
    node.hb_status_at = 0.0
    node.worker(write, audio=_block(0.1))
    assert node.wrapper.state.warnings == []
    assert "Device Out 'Headset': dropouts ended (late 2 since it started)" in caplog.text
    node.worker(_context("stop"))


@pytest.mark.integration
def test_the_status_tool_reports_each_running_node_and_open_device(
    graph_with_library_system, app_state, system
):
    app_state.save_device(AudioDevice("Headset", output=HEADSET))
    mod = importlib.import_module("haybale_audio.nodes.device_out")
    node: Any = make_node(graph_with_library_system, mod.DeviceOutNode.class_identity.registry_key).node
    node.output.device = "Headset"
    node.on_assembly()  # the badge reads the devices, and the state knows the node uses it
    assert _status_tool(app_state)["nodes"] == [], "not running"
    assert [row["running"] for row in _status_tool(app_state, detail=True)["nodes"]] == [False]

    assert node.worker(_context("write"), audio=_block(0.1)) == "next"
    report = _status_tool(app_state)
    (row,) = report["nodes"]
    assert (row["node_id"], row["node"], row["device"]) == (node.node_id, "Device Out", "Headset")
    assert {"stalls", "late", "dropped_frames", "dropped_blocks", "latency_ms"} <= set(row["counters"])
    assert row["counters"]["late"] == 0
    assert row["status"].startswith("Playing"), "the status as the card shows it"
    (device,) = [d for d in report["devices"] if d["device"] == "Headset"]
    assert (device["side"], device["state"]) == ("output", "working")
    assert device["numbers"]["sample_rate"] == 48000
    assert report["summary"].startswith("1 audio nodes running, 0 with dropouts")
    node.worker(_context("stop"))
