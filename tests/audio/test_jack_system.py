"""The JACK sound system (Linux), against a fake ``jack`` module standing in for PipeWire's JACK layer."""

from __future__ import annotations

import sys
import threading
import time
import types
from typing import Any

import numpy as np
import pytest

from haybale_audio.io.device import DeviceInput, DeviceOutput, device_options
from haybale_audio.io.jack_system import JackInputBackend, JackOutputBackend, JackSystem, catalogue
from haybale_audio.io.portaudio_system import PortAudioSystem
from haybale_audio.io.sound_system import sound_system
from haybale_audio.value import AudioBlock
from haywire.api import Refusal
from tests.wait import wait_until

pytestmark = pytest.mark.unit

HEADSET = "HyperX Virtual Surround Sound Analog Stereo"
BUILT_IN = "Built-in Audio Analog Stereo"


class FakePort:
    def __init__(self, client: str, shortname: str, is_input: bool, physical: bool = False) -> None:
        self.name = f"{client}:{shortname}"
        self.shortname = shortname
        self.is_input = is_input
        self.is_output = not is_input
        self.is_physical = physical
        self.buffer = np.zeros(8192, dtype=np.float32)
        self.frames = 1024

    def get_array(self) -> np.ndarray:
        return self.buffer[: self.frames]


def _card(client: str) -> list[FakePort]:
    """A card's ports as PipeWire's JACK layer lists them: microphone, speakers, and their monitor."""
    return [
        FakePort(client, "capture_FL", is_input=False, physical=True),
        FakePort(client, "capture_FR", is_input=False, physical=True),
        FakePort(client, "playback_FL", is_input=True, physical=True),
        FakePort(client, "playback_FR", is_input=True, physical=True),
        FakePort(client, "monitor_FL", is_input=False),
        FakePort(client, "monitor_FR", is_input=False),
    ]


class FakeServer:
    """The JACK server the fake clients reach: its ports, rate and period, and the clients made."""

    def __init__(self) -> None:
        self.ports: list[FakePort] = [
            *_card(HEADSET),
            *_card(BUILT_IN),
            FakePort("Quickshell Peak Detect/quickshell", "input_FL", is_input=True),
            FakePort("Quickshell Peak Detect/quickshell", "input_FR", is_input=True),
            FakePort("Quickshell Peak Detect/quickshell", "monitor_FL", is_input=False),
            FakePort("Quickshell Peak Detect/quickshell", "monitor_FR", is_input=False),
        ]
        self.samplerate = 48000
        self.blocksize = 1024
        self.answers = True
        self.clients: list[Any] = []  # the fake jack module's Client objects

    def port(self, name: str) -> FakePort:
        return next(port for port in self.ports if port.name == name)


class FakeRingBuffer:
    def __init__(self, size: int) -> None:
        self.size = size
        self.data = b""

    @property
    def read_space(self) -> int:
        return len(self.data)

    @property
    def write_space(self) -> int:
        return self.size - 1 - len(self.data)

    def write(self, data: bytes) -> int:
        taken = bytes(data)[: self.write_space]
        self.data += taken
        return len(taken)

    def read(self, size: int) -> bytes:
        taken, self.data = self.data[:size], self.data[size:]
        return taken

    def reset(self) -> None:
        self.data = b""


class _Ports:
    def __init__(self, client: Any, is_input: bool) -> None:
        self._client, self._is_input = client, is_input

    def register(self, shortname: str) -> FakePort:
        port = FakePort(self._client.name, shortname, self._is_input)
        self._client.own.append(port)
        return port


def _jack_module(server: FakeServer) -> types.ModuleType:
    jack = types.ModuleType("jack")

    class JackOpenError(Exception):
        pass

    class CallbackExit(Exception):
        pass

    class Client:
        def __init__(self, name: str, no_start_server: bool = False) -> None:
            if not server.answers:
                raise JackOpenError(name)
            taken = {client.name for client in server.clients if not client.closed}
            self.name = name if name not in taken else f"{name}-{len(taken):02d}"
            self.samplerate, self.blocksize = server.samplerate, server.blocksize
            self.own: list[FakePort] = []
            self.inports, self.outports = _Ports(self, True), _Ports(self, False)
            self.callbacks: dict[str, Any] = {}
            self.links: list[tuple[str, str]] = []
            self.active = self.closed = False
            server.clients.append(self)

        def get_ports(self, is_audio: bool = False) -> list[FakePort]:
            return [*server.ports, *(p for c in server.clients if not c.closed for p in c.own)]

        def set_process_callback(self, callback: Any) -> None:
            self.callbacks["process"] = callback

        def set_xrun_callback(self, callback: Any) -> None:
            self.callbacks["xrun"] = callback

        def set_shutdown_callback(self, callback: Any) -> None:
            self.callbacks["shutdown"] = callback

        def set_blocksize_callback(self, callback: Any) -> None:
            self.callbacks["blocksize"] = callback

        def set_port_connect_callback(self, callback: Any, only_available: bool = True) -> None:
            self.callbacks["connect"] = callback

        def set_port_registration_callback(self, callback: Any, only_available: bool = True) -> None:
            if self.active:
                raise RuntimeError("JACK takes callbacks only before activate()")
            self.callbacks["registration"] = callback

        def activate(self) -> None:
            self.active = True

        def deactivate(self) -> None:
            for source, destination in self.links:
                self.callbacks["connect"](self.find(source), self.find(destination), False)
            self.links, self.active = [], False

        def close(self) -> None:
            self.closed = True

        def connect(self, source: Any, destination: Any) -> None:
            self.links.append((getattr(source, "name", source), getattr(destination, "name", destination)))

        def find(self, name: str) -> FakePort | None:
            return next((port for port in self.get_ports() if port.name == name), None)

        def run(self, frames: int | None = None) -> None:
            """One period of the server: the device's clock, carrying audio along the links."""
            frames = frames or self.blocksize
            for port in [*server.ports, *self.own]:
                port.frames = frames
            mine = [(self.find(a), self.find(b)) for a, b in self.links]
            for source, destination in mine:  # into this client: the microphone's audio
                if source is not None and destination in self.own:
                    destination.buffer[:frames] = source.buffer[:frames]
            self.callbacks["process"](frames)
            for source, destination in mine:  # out of this client: to the speakers
                if destination is not None and source in self.own:
                    destination.buffer[:frames] = source.buffer[:frames]

        def unplug(self, client: str) -> None:
            """The device goes: its ports leave, and JACK reports each lost link with the port gone."""
            server.ports = [port for port in server.ports if not port.name.startswith(f"{client}:")]
            for source, destination in self.links:
                self.callbacks["connect"](self.find(source), self.find(destination), False)

    jack.Client = Client  # type: ignore[attr-defined]
    jack.JackOpenError = JackOpenError  # type: ignore[attr-defined]
    jack.CallbackExit = CallbackExit  # type: ignore[attr-defined]
    jack.RingBuffer = FakeRingBuffer  # type: ignore[attr-defined]
    return jack


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> FakeServer:
    """PipeWire's JACK layer as the fake ``jack`` module serves it, on Linux."""
    fake = FakeServer()
    monkeypatch.setitem(sys.modules, "jack", _jack_module(fake))
    monkeypatch.setattr(sys, "platform", "linux")
    return fake


def _stream_client(server: FakeServer, role: str) -> Any:
    return next(client for client in server.clients if client.name.startswith(f"Haywire {role}"))


# --- which sound system -----------------------------------------------------------


def test_linux_with_a_jack_server_uses_jack(server):
    assert isinstance(sound_system(), JackSystem)
    assert all(client.closed for client in server.clients), "the probe closes its client"


def test_linux_without_a_jack_server_uses_portaudio(server):
    server.answers = False
    assert isinstance(sound_system(), PortAudioSystem)


def test_linux_without_libjack_uses_portaudio(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    assert isinstance(sound_system(), PortAudioSystem), "the audio tests' conftest makes import jack fail"


@pytest.mark.parametrize("platform", ["darwin", "win32"])
def test_macos_and_windows_use_portaudio_even_with_jack(server, monkeypatch, platform):
    monkeypatch.setattr(sys, "platform", platform)
    assert isinstance(sound_system(), PortAudioSystem)


# --- the device menus ---------------------------------------------------------------


def test_each_card_is_an_entry_recording_its_microphone_not_its_monitor(server):
    entries, default = catalogue("input", server.ports, 48000)
    assert [(e.name, e.channels) for e in entries] == [(HEADSET, 2), (BUILT_IN, 2)]
    assert default is not None
    assert default.name == HEADSET, "the first physical port's client"


def test_cards_and_programs_are_entries_to_play_on(server):
    entries, default = catalogue("output", server.ports, 48000)
    assert [e.name for e in entries] == [HEADSET, BUILT_IN, "Quickshell Peak Detect/quickshell"]
    assert default is not None
    assert default.name == HEADSET


def test_this_librarys_own_clients_are_not_listed(server):
    JackOutputBackend().open(BUILT_IN, 48000, 2)
    entries, _ = catalogue("input", _stream_client(server, "Device Out").get_ports(), 48000)
    assert not [e for e in entries if e.name.startswith("Haywire")]


def test_menus_list_what_jack_lists_now_without_a_refresh(server):
    assert device_options("input") == {
        "System default": "System default — 2 in · 48 kHz",
        HEADSET: f"{HEADSET} — 2 in · 48 kHz",
        BUILT_IN: f"{BUILT_IN} — 2 in · 48 kHz",
    }
    server.ports = [port for port in server.ports if not port.name.startswith(HEADSET)]
    assert HEADSET not in device_options("input"), "unplugged: gone from the next menu"
    assert JackSystem().refresh()


def test_the_watch_reports_each_port_coming_or_going_and_the_server_stopping(server):
    changes: list[bool] = []
    watch = JackSystem().watch(lambda: changes.append(True))
    assert watch is not None
    assert watch.alive
    client = server.clients[-1]
    assert client.active, "the server tells only an active client"
    assert not client.own, "a client with no ports of its own"
    client.callbacks["registration"](None, True)
    client.callbacks["registration"](None, False)
    assert changes == [True, True]
    client.callbacks["shutdown"](None, "server stopped")
    assert not watch.alive
    assert len(changes) == 3, "a server that stops is a change too"
    watch.close()
    assert client.closed


def test_no_watch_without_a_jack_server(server):
    server.answers = False
    assert JackSystem().watch(lambda: None) is None


def test_portaudio_has_no_watch():
    assert PortAudioSystem().watch(lambda: None) is None


# --- opening a stream ---------------------------------------------------------------


def _callback(blocks: list[tuple[np.ndarray, bool]]) -> Any:
    def record(data: np.ndarray, overflowed: bool, missed: int) -> None:
        assert missed == 0, "JACK reports lost input by its xruns"
        blocks.append((data.copy(), overflowed))

    return record


def test_a_device_jack_does_not_list_is_refused(server):
    with pytest.raises(Refusal, match="no such device. Is it plugged in"):
        JackInputBackend().open("USB Headset", 48000, 2, 256, _callback([]))
    assert all(client.closed for client in server.clients)


def test_a_rate_other_than_the_servers_is_refused(server):
    with pytest.raises(Refusal, match="runs every device at 48000 Hz"):
        JackInputBackend().open(HEADSET, 44100, 2, 256, _callback([]))


def test_no_jack_server_is_refused_in_plain_words(server):
    backend = JackInputBackend()
    server.answers = False
    with pytest.raises(Refusal, match="does not answer through JACK"):
        backend.open(HEADSET, 48000, 2, 256, _callback([]))


def test_device_info_is_the_servers_rate_and_the_microphones_channels(server):
    assert JackInputBackend().device_info(None) == (48000, 2)
    assert JackOutputBackend().device_info("Quickshell Peak Detect/quickshell") == (48000, 2)


# --- recording ----------------------------------------------------------------------


def test_input_links_the_microphone_and_delivers_blocks_of_the_asked_size(server):
    blocks: list[tuple[np.ndarray, bool]] = []
    stream = JackInputBackend().open(HEADSET, 48000, 2, 256, _callback(blocks))
    stream.start()
    client = _stream_client(server, "Device In")
    assert client.links == [
        (f"{HEADSET}:capture_FL", f"{client.name}:in_1"),
        (f"{HEADSET}:capture_FR", f"{client.name}:in_2"),
    ]
    server.port(f"{HEADSET}:capture_FL").buffer[:1024] = 0.25
    server.port(f"{HEADSET}:capture_FR").buffer[:1024] = -0.5
    client.run()
    assert [data.shape for data, _ in blocks] == [(256, 2)] * 4, "a 1024-frame period, four blocks"
    assert blocks[0][0][0].tolist() == [0.25, -0.5], "channel 1 is the left microphone"
    assert stream.latency == pytest.approx(1024 / 48000)


def test_a_period_that_is_not_a_multiple_of_the_block_carries_the_rest(server):
    blocks: list[tuple[np.ndarray, bool]] = []
    stream = JackInputBackend().open(HEADSET, 48000, 2, 300, _callback(blocks))
    stream.start()
    client = _stream_client(server, "Device In")
    server.port(f"{HEADSET}:capture_FL").buffer[:1024] = np.arange(1024)
    client.run()
    client.run()
    assert len(blocks) == 6, "2048 frames: six blocks of 300, 248 waiting"
    assert blocks[3][0][0, 0] == 900, "the rest of the first period starts the fourth block"
    assert blocks[4][0][0, 0] == 176


def test_input_started_again_carries_nothing_from_before_its_stop(server):
    blocks: list[tuple[np.ndarray, bool]] = []
    stream = JackInputBackend().open(HEADSET, 48000, 2, 300, _callback(blocks))
    stream.start()
    client = _stream_client(server, "Device In")
    server.port(f"{HEADSET}:capture_FL").buffer[:1024] = 1.0
    client.run()
    assert len(blocks) == 3, "124 frames of 1.0 wait for the next period"
    stream.stop()
    stream.start()
    server.port(f"{HEADSET}:capture_FL").buffer[:1024] = 2.0
    client.run()
    assert blocks[3][0][0, 0] == 2.0, "the first block after the pause starts with the new period"


def test_a_lost_period_marks_the_next_block(server):
    blocks: list[tuple[np.ndarray, bool]] = []
    stream = JackInputBackend().open(HEADSET, 48000, 2, 1024, _callback(blocks))
    stream.start()
    client = _stream_client(server, "Device In")
    client.callbacks["xrun"](0.0)
    client.run()
    client.run()
    assert [overflowed for _, overflowed in blocks] == [True, False]


def test_an_unplugged_device_ends_the_recording_but_a_stop_does_not(server):
    stream = JackInputBackend().open(HEADSET, 48000, 2, 256, _callback([]))
    stream.start()
    stream.stop()
    assert stream.failure is None, "the stream's own unlinking"
    stream.start()
    _stream_client(server, "Device In").unplug(HEADSET)
    assert stream.failure == "the device went away (was it unplugged?)"


def test_a_server_that_stops_ends_the_recording(server):
    stream = JackInputBackend().open(HEADSET, 48000, 2, 256, _callback([]))
    stream.start()
    _stream_client(server, "Device In").callbacks["shutdown"](None, "PipeWire stopped")
    assert stream.failure == "the sound server stopped (PipeWire stopped)"


def test_an_input_line_closes_when_its_device_goes_away(server):
    device = DeviceInput(HEADSET, block_size=256, backend=JackInputBackend())
    device.open()
    client = _stream_client(server, "Device In")
    client.run()
    assert device.read() is not None
    client.run()  # PipeWire keeps an unlinked client running: silence would go on
    client.unplug(HEADSET)
    line = device.line
    assert line is not None
    assert wait_until(lambda: line.closed), "the Line closes on its own thread"
    assert line.failure == "the device went away (was it unplugged?)"
    device.close()


# --- playing ------------------------------------------------------------------------


def _frames(value: float, frames: int, channels: int = 2) -> np.ndarray:
    return np.full((frames, channels), value, dtype=np.float32)


def test_output_holds_two_periods_unless_the_device_buffer_asks_more(server):
    assert JackOutputBackend().open(HEADSET, 48000, 2).buffer_frames == 2048
    assert JackOutputBackend().open(HEADSET, 48000, 2, latency=0.01).buffer_frames == 2048
    assert JackOutputBackend().open(HEADSET, 48000, 2, latency=0.3).buffer_frames == 14400


def test_output_room_grows_by_a_period_as_the_device_plays(server):
    stream = JackOutputBackend().open(HEADSET, 48000, 2)
    stream.start()
    client = _stream_client(server, "Device Out")
    assert client.links == [
        (f"{client.name}:out_1", f"{HEADSET}:playback_FL"),
        (f"{client.name}:out_2", f"{HEADSET}:playback_FR"),
    ]
    assert stream.write_available == 2048
    assert not stream.write(_frames(0.5, 2048))
    assert stream.write_available == 0
    client.run()
    assert stream.write_available == 1024
    assert server.port(f"{HEADSET}:playback_FL").buffer[:1024].tolist() == [0.5] * 1024


def test_output_that_ran_dry_says_so_on_the_next_write(server):
    stream = JackOutputBackend().open(HEADSET, 48000, 2)
    stream.start()
    client = _stream_client(server, "Device Out")
    client.run()
    assert not stream.write(_frames(0.5, 512)), "silence before the first audio is no underrun"
    client.run()
    assert server.port(f"{HEADSET}:playback_FL").buffer[512:1024].tolist() == [0.0] * 512, "padded"
    assert not stream.write(_frames(0.5, 256)), "the first audio's period is the start, no underrun"
    client.run()
    assert stream.write(_frames(0.5, 256)), "ran dry while playing"
    assert not stream.write(_frames(0.5, 256))


def test_output_started_again_plays_nothing_from_before_its_stop(server):
    stream = JackOutputBackend().open(HEADSET, 48000, 2)
    stream.start()
    client = _stream_client(server, "Device Out")
    client.run()
    stream.write(_frames(0.5, 2048))
    stream.stop()
    stream.start()
    assert stream.write_available == 2048, "the ring is empty again"
    client.run()
    assert server.port(f"{HEADSET}:playback_FL").buffer[:1024].tolist() == [0.0] * 1024
    assert not stream.write(_frames(0.5, 256)), "starting again is no underrun"


def test_output_follows_a_change_of_period(server):
    stream = JackOutputBackend().open(HEADSET, 48000, 2)
    _stream_client(server, "Device Out").callbacks["blocksize"](256)
    assert stream.buffer_frames == 512


def test_device_output_measures_the_period_through_jack(server):
    out = DeviceOutput(HEADSET, prefill_blocks=4, backend=JackOutputBackend())
    block = AudioBlock(np.zeros((2, 256), dtype=np.float32), 48000)
    out.write(block)
    client = _stream_client(server, "Device Out")
    done = threading.Event()

    def clock() -> None:
        # The device's clock, and a flow ahead of it (six blocks a period, four played), so the
        # ring fills however late the threads run: a period taken from a full ring measures one.
        while not done.wait(1024 / 48000):
            for _ in range(6):
                out.write(block)
            client.run()

    thread = threading.Thread(target=clock, daemon=True)
    thread.start()
    try:
        assert wait_until(lambda: out.period_frames == 1024, timeout_s=10)
    finally:
        done.set()
        thread.join()
        out.close()


def test_an_output_line_closes_when_its_device_goes_away(server):
    out = DeviceOutput(HEADSET, prefill_blocks=1, backend=JackOutputBackend())
    out.write(AudioBlock(np.zeros((2, 256), dtype=np.float32), 48000))
    line = out.line
    assert line is not None
    _stream_client(server, "Device Out").unplug(HEADSET)
    assert wait_until(lambda: line.closed)
    assert line.lost_text == (
        f"Lost the output device '{HEADSET}': the device went away (was it unplugged?)."
    )
    start = time.monotonic()
    out.close()
    assert time.monotonic() - start < 1.0
