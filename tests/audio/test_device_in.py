"""DeviceInput, its Line and the Device In node, against a fake input device."""

from __future__ import annotations

import importlib
import sys
import threading
from typing import Any
from unittest.mock import MagicMock

import numpy as np
import pytest

from haybale_audio.io.device import (
    DeviceInput,
    own_lines,
)
from haybale_audio.io.lines import LINE_BLOCK
from haybale_audio.io.streams import InputCallback
from tests.conftest import make_node
from tests.wait import wait_until

pytestmark = pytest.mark.unit


class FakeInputStream:
    """Stands in for the device: the test calls ``feed`` where the device would call back."""

    def __init__(self, channels: int, block_size: int, callback: InputCallback) -> None:
        self.state = "open"
        self.channels = channels
        self.block_size = block_size
        self.callback = callback
        self.latency = 0.0053
        self.failure: str | None = None
        self.delivered: int | None = None  # the callback is Python's

    def start(self) -> None:
        self.state = "started"

    def stop(self) -> None:
        self.state = "stopped"

    def close(self) -> None:
        self.state = "closed"

    def feed(
        self, value: float = 0.0, frames: int | None = None, overflowed: bool = False, missed: int = 0
    ) -> None:
        """Deliver one interleaved (frames, channels) block, as PortAudio does."""
        data = np.full((frames or self.block_size, self.channels), value, dtype=np.float32)
        self.callback(data, overflowed, missed)


class FakeInputBackend:
    def __init__(self, rate: int = 48000, channels: int = 2) -> None:
        self.rate, self.channels = rate, channels
        self.stream: FakeInputStream | None = None
        self.opened: tuple[Any, int, int, int] | None = None

    def device_info(self, device: str | int | None) -> tuple[int, int]:
        return self.rate, self.channels

    def open(
        self,
        device: str | int | None,
        sample_rate: int,
        channels: int,
        block_size: int,
        callback: InputCallback,
    ) -> FakeInputStream:
        self.opened = (device, sample_rate, channels, block_size)
        self.stream = FakeInputStream(channels, block_size, callback)
        return self.stream


def _opened(backend: FakeInputBackend, **kwargs: Any) -> tuple[DeviceInput, FakeInputStream]:
    device = DeviceInput(None, backend=backend, **kwargs)
    device.open()
    assert backend.stream is not None
    return device, backend.stream


def test_the_line_opens_the_device_whole_and_the_user_converts_to_its_settings():
    """The device opens at its own rate with all its channels; the user's blocks are its own."""
    backend = FakeInputBackend(rate=48000, channels=2)
    device, stream = _opened(backend, sample_rate=16000, channels=6, block_size=128)
    assert backend.opened == (None, 48000, 2, LINE_BLOCK)
    assert (device.sample_rate, device.channels) == (16000, 2)
    for _ in range(8):
        stream.feed(0.5)
    blocks = [device.read() for _ in range(4)]
    assert all(b is not None and (b.sample_rate, b.channels, b.frames) == (16000, 2, 128) for b in blocks)
    device.close()


def test_a_block_size_other_than_the_lines_is_cut_from_its_blocks():
    device, stream = _opened(FakeInputBackend(channels=1), block_size=100)
    stream.feed(0.25)  # 256 frames: two blocks of 100, and 56 kept for the next
    sizes = [block.frames for block in (device.read(), device.read()) if block is not None]
    assert sizes == [100, 100]
    stream.feed(0.25)
    assert device.read() is not None, "the 56 left and the next block's first 44"
    device.close()


def test_the_callback_keeps_its_own_copy_of_the_block():
    device, stream = _opened(FakeInputBackend(channels=1))
    data = np.ones((256, 1), dtype=np.float32)
    stream.callback(data, False, 0)
    data[:] = 0  # PortAudio reuses its buffer for the next block
    block = device.read()
    assert block is not None
    assert np.allclose(block.data, 1.0)
    device.close()


def test_close_stops_the_stream_and_ends_a_waiting_read():
    device, stream = _opened(FakeInputBackend())
    result: list[Any] = []
    reader = threading.Thread(target=lambda: result.append(device.read()))
    reader.start()
    device.close()
    reader.join(timeout=5)
    assert not reader.is_alive()
    assert result == [None]
    assert stream.state == "closed"


def test_named_channels_open_the_device_up_to_the_highest_and_keep_those():
    backend = FakeInputBackend(channels=8)
    device, stream = _opened(backend, channels=(3, 4, 5, 6, 7))  # 4-8, counted from 1
    assert backend.opened == (None, 48000, 8, 256)
    assert device.channels == 5
    data = np.tile(np.arange(8, dtype=np.float32), (256, 1))  # each channel holds its own number
    stream.callback(data, False, 0)
    block = device.read()
    assert block is not None
    assert block.data[:, 0].tolist() == [3, 4, 5, 6, 7]
    assert block.data.flags.c_contiguous
    device.close()


def test_a_stream_the_sound_system_ended_waits_and_records_again_from_a_new_line():
    backend = FakeInputBackend()
    waited: list[str] = []
    device = DeviceInput(None, backend=backend, on_wait=waited.append)
    device.open()
    stream = backend.stream
    assert stream is not None
    stream.feed(0.1)
    assert device.read() is not None
    stream.failure = "the device went away (was it unplugged?)"
    assert wait_until(lambda: stream.state == "closed"), "the Line closes on its own thread"
    result: list[Any] = []
    reader = threading.Thread(target=lambda: result.append(device.read()), daemon=True)
    reader.start()
    assert wait_until(lambda: backend.stream is not stream), "the device is taken again"
    assert waited == ["Lost the default input device: the device went away (was it unplugged?)."]
    assert wait_until(lambda: device.running), "counted on the new Line: its blocks reach it"
    again = backend.stream
    assert again is not None
    again.feed(0.3)
    reader.join(timeout=5)
    assert result
    assert result[0] is not None
    assert round(float(result[0].data[0, 0]), 1) == 0.3
    device.close()


# --- the node ----------------------------------------------------------------


def _context(pin: str) -> MagicMock:
    ctx = MagicMock()
    ctx.control_pin = pin
    return ctx


def _node(graph: Any, monkeypatch: pytest.MonkeyPatch, backend: FakeInputBackend) -> Any:
    """A Device In outside an app, whose Lines open ``backend``."""
    mod = importlib.import_module("haybale_audio.nodes.device_in")
    monkeypatch.setattr(mod, "device_lines", lambda: own_lines(input_backend=backend))
    cls = mod.DeviceInNode
    wrapper = make_node(graph, cls.class_identity.registry_key, position=(0, 0))
    assert isinstance(wrapper.node, cls), "an unknown key yields an ErrorNode"
    return wrapper.node


def _subscribed(node: Any) -> None:
    cb = importlib.import_module("haybale_audio.types.callback").AUDIO_CALLBACK
    node.value = lambda port_id: {"edge": cb(name="listener")} if port_id == "callbacks" else None


@pytest.mark.integration
def test_node_without_subscriber_does_not_open_the_device(graph_with_library_system, monkeypatch):
    backend = FakeInputBackend()
    node = _node(graph_with_library_system, monkeypatch, backend)
    assert node.worker(_context("start")) is None
    assert backend.stream is None
    assert node.ports["recording.status"].get_value() == "No subscriber: connect an Audio Event"


@pytest.mark.integration
def test_node_delivers_device_blocks_to_its_subscribers_and_stops(graph_with_library_system, monkeypatch):
    backend = FakeInputBackend(rate=44100, channels=2)
    node = _node(graph_with_library_system, monkeypatch, backend)
    _subscribed(node)
    ctx = _context("start")
    assert node.worker(ctx) == "started"
    assert backend.opened == (None, 44100, 2, 256), "device default rate, all channels"
    stream = backend.stream
    assert stream is not None
    for value in (0.1, 0.2, 0.3):
        stream.feed(value)
    assert wait_until(lambda: ctx.emit_callback.call_count >= 3)
    assert node.worker(_context("stop")) == "stopped"
    assert stream.state == "closed"
    assert node.ports["recording.status"].get_value() == "Stopped"

    payloads = [c.kwargs["payload"] for c in ctx.emit_callback.call_args_list]
    assert ctx.emit_callback.call_args_list[0].kwargs["event_name"] == ["listener"]
    assert "backlog" not in ctx.emit_callback.call_args_list[0].kwargs, "a block stream is never pooled"
    assert [p["block_number"] for p in payloads] == [0, 1, 2]
    assert [round(float(p["audio"].data[0, 0]), 1) for p in payloads] == [0.1, 0.2, 0.3]
    assert all((p["audio"].sample_rate, p["audio"].channels) == (44100, 2) for p in payloads)


@pytest.mark.integration
def test_node_settings_choose_rate_and_channels(graph_with_library_system, monkeypatch):
    backend = FakeInputBackend(rate=48000, channels=2)
    node = _node(graph_with_library_system, monkeypatch, backend)
    _subscribed(node)
    node.recording.sample_rate = "16000"
    node.recording.channels = "1"
    node.recording.block_size = 512
    assert node.worker(_context("start")) == "started"
    assert backend.opened == (None, 48000, 2, LINE_BLOCK), "the device opens whole"
    device = node.hb_input
    assert (device.sample_rate, device.channels, device.block_size) == (16000, 1, 512)
    node.worker(_context("stop"))


@pytest.mark.integration
def test_node_closes_the_device_on_shutdown(graph_with_library_system, monkeypatch):
    backend = FakeInputBackend()
    node = _node(graph_with_library_system, monkeypatch, backend)
    _subscribed(node)
    node.worker(_context("start"))
    node.on_shutdown(_context("shutdown"))
    assert backend.stream is not None
    assert backend.stream.state == "closed"
    assert node.hb_pump is None


def test_input_the_device_never_delivered_is_counted_from_when_the_user_took_the_line():
    backend = FakeInputBackend()
    first, stream = _opened(backend)
    stream.feed(missed=480)
    stream.feed()
    stream.feed(missed=96)
    assert first.missed_frames == 576
    assert first.missed_seconds == pytest.approx(0.012)
    assert first.line is not None
    assert first.line.gaps == 2
    second = DeviceInput(None, lines=first._lines)
    second.open()
    assert second.line is first.line, "one Line"
    assert second.missed_frames == 0, "what the Line missed before this user is not its loss"
    stream.feed(missed=48)
    assert (first.missed_frames, second.missed_frames) == (624, 48)
    first.close()
    second.close()
    assert second.missed_seconds == 0.0


# --- refreshing the device list -----------------------------------------------


class _FakeStream:
    def __init__(self) -> None:
        self.closed = False


def _fake_sounddevice() -> Any:
    sd = MagicMock()
    sd._StreamBase = _FakeStream
    sd.InputStream = type("InputStream", (_FakeStream,), {})
    sd.OutputStream = type("OutputStream", (_FakeStream,), {})
    sd.RawInputStream = type("RawInputStream", (_FakeStream,), {})
    sd.RawOutputStream = type("RawOutputStream", (_FakeStream,), {})
    return sd


def _blocking_portaudio(monkeypatch) -> tuple[Any, list[tuple[int, bool, int]], threading.Event]:
    """Open an input through ``PortAudioInputBackend`` where haywire-audiocore does not load.

    Returns the stream it made, the (frames, overflowed, missed) of each block it passed on, and
    an event set once both blocks were passed on.
    """
    from haybale_audio.io.portaudio_system import PortAudioInputBackend

    sd = _fake_sounddevice()
    sd.query_devices.return_value = []

    class InputStream(_FakeStream):
        """PortAudio's blocking stream: two blocks recorded, the second after an overflow."""

        latency = 0.01

        def __init__(self, **kwargs: Any) -> None:
            super().__init__()
            silence, sound = np.zeros((256, 1), dtype=np.float32), np.ones((256, 1), dtype=np.float32)
            self.pending = [(silence, False), (sound, True)]

        @property
        def read_available(self) -> int:
            return 256 * len(self.pending)

        def read(self, frames: int) -> tuple[np.ndarray, bool]:
            return self.pending.pop(0)

        def start(self) -> None: ...
        def stop(self) -> None: ...

        def close(self) -> None:
            self.closed = True

    sd.InputStream = InputStream
    monkeypatch.setitem(sys.modules, "sounddevice", sd)
    monkeypatch.setattr("haybale_audio.io.portaudio_system.rt_library", lambda: None)
    monkeypatch.setattr("haybale_audio.io.portaudio_system._index", lambda device, kind: 0)
    monkeypatch.setattr("haybale_audio.io.portaudio_system._extra_settings", lambda sd, index, kind: None)
    blocks: list[tuple[int, bool, int]] = []
    done = threading.Event()

    def callback(data: np.ndarray, overflowed: bool, missed: int) -> None:
        blocks.append((len(data), overflowed, missed))
        if len(blocks) == 2:
            done.set()

    stream = PortAudioInputBackend().open(None, 48000, 1, 256, callback)
    return stream, blocks, done


def test_without_the_c_library_a_thread_reads_portaudios_blocking_stream(monkeypatch):
    """The fallback reads whole blocks with PortAudio's overflow flag; it cannot count what was lost."""
    from haybale_audio.io.portaudio_system import BlockingInput

    stream, blocks, done = _blocking_portaudio(monkeypatch)
    assert isinstance(stream, BlockingInput)
    assert stream.delivered is None
    stream.start()
    assert done.wait(2.0)
    stream.close()
    assert blocks == [(256, False, 0), (256, True, 0)]


def test_a_failed_open_does_not_block_the_refresh(monkeypatch):
    """A stream that fails to open stays reachable from the error and from its callback; the
    refresh must not count it, even while the node keeps the Refusal (#279).
    """
    from haybale_audio.io.device import refresh_devices
    from haybale_audio.io.portaudio_system import PortAudioInputBackend, PortAudioOutputBackend
    from haywire.api import Refusal

    sd = _fake_sounddevice()
    sd.PortAudioError = _PortAudioError
    sd.query_devices.return_value = []

    def half_made(base: type) -> type:
        def __init__(self: Any, **kwargs: Any) -> None:
            _FakeStream.__init__(self)
            self.callback = lambda: self  # sounddevice's callback closure refers to the stream
            raise _HOST_ERROR

        return type(base.__name__, (base,), {"__init__": __init__})

    sd.InputStream = half_made(sd.InputStream)
    sd.OutputStream = half_made(sd.OutputStream)
    sd._StreamBase = half_made(sd._StreamBase)  # the C callbacks' stream, where the library loads
    monkeypatch.setitem(sys.modules, "sounddevice", sd)
    kept = []
    with pytest.raises(Refusal) as into:
        PortAudioInputBackend().open(None, 48000, 2, 256, lambda data, overflowed, missed: None)
    kept.append(into.value)
    with pytest.raises(Refusal) as out:
        PortAudioOutputBackend().open(None, 48000, 2)
    kept.append(out.value)
    assert refresh_devices(), "the streams never opened"
    assert all(isinstance(refusal.__cause__, _PortAudioError) for refusal in kept), "the cause stays"


# --- a device that does not open ------------------------------------------------


class _PortAudioError(Exception):
    """Stands in for ``sounddevice.PortAudioError``: (message, code)."""


_HOST_ERROR = _PortAudioError("Unanticipated host error", -9999)


@pytest.mark.integration
def test_device_out_shows_why_the_device_did_not_open(graph_with_library_system, monkeypatch):
    from haywire.api import Refusal

    mod = importlib.import_module("haybale_audio.nodes.device_out")

    class _BusyOutput:
        def device_info(self, device: Any) -> tuple[int, int]:
            return 48000, 2

        def open(self, *args: Any, **kwargs: Any) -> Any:
            raise Refusal("Cannot open the default output device: it is unavailable.")

    monkeypatch.setattr(mod, "device_lines", lambda: own_lines(output_backend=_BusyOutput()))
    key = mod.DeviceOutNode.class_identity.registry_key
    wrapper = make_node(graph_with_library_system, key, position=(0, 0))
    node = wrapper.node
    block = importlib.import_module("haybale_audio.value").AudioBlock.silence(2, 256, 48000)
    with pytest.raises(Refusal):
        node.worker(_context("write"), audio=block)
    assert node.ports["output.status"].get_value().startswith("Error: Cannot open the default output device")
    assert isinstance(node, mod.DeviceOutNode)
    assert node.hb_output is None
