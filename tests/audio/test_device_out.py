"""FrameFifo, channel fitting, DeviceOutput, its Line and the Device Out node, against a fake device."""

from __future__ import annotations

import importlib
import sys
import threading
from typing import Any
from unittest.mock import MagicMock

import numpy as np
import pytest

from haybale_audio.dsp.channels import fit
from haybale_audio.dsp.fifo import FrameFifo
from haybale_audio.io.device import DeviceOutput, device_options, own_lines
from haybale_audio.io.rings import PyMixer, PyRing
from haybale_audio.io.streams import OutputRing
from haybale_audio.manager.dropouts import DEVICE_DRY, DropoutWatch
from haybale_audio.value import AudioBlock
from tests.conftest import make_node
from tests.wait import wait_until

pytestmark = pytest.mark.unit


class FakeStream:
    """A device that plays the sum of its rings, as haywire-audiocore's mixer does.

    It plays one ``period`` at a time, when the test calls it.
    """

    def __init__(self, channels: int = 2, holds_buffer: bool = False) -> None:
        self.state = "open"
        self.mixer = PyMixer(channels)
        self.holds_buffer = holds_buffer
        self.latency = 0.005
        self.failure: str | None = None

    def start(self) -> None:
        self.state = "started"

    def stop(self) -> None:
        self.state = "stopped"

    def close(self) -> None:
        self.mixer.clear()
        self.state = "closed"

    @property
    def delivered(self) -> int:
        return self.mixer.delivered

    @property
    def period_frames(self) -> int:
        return self.mixer.period_frames

    def ring(self, frames: int) -> PyRing:
        return self.mixer.ring(frames)

    def play(self, ring: OutputRing) -> None:
        assert isinstance(ring, PyRing)
        self.mixer.add(ring)

    def pause(self, ring: OutputRing) -> None:
        assert isinstance(ring, PyRing)
        self.mixer.remove(ring)
        ring.reset()

    def drop(self, ring: OutputRing) -> None:
        assert isinstance(ring, PyRing)
        self.mixer.remove(ring)

    def period(self, frames: int = 256) -> np.ndarray:
        """Play one device period: (``frames``, channels), the sum of the rings."""
        return self.mixer.mix(frames)


class FakeBackend:
    def __init__(self, rate: int = 48000, channels: int = 2, holds_buffer: bool = False) -> None:
        self.rate, self.channels = rate, channels
        self.holds_buffer = holds_buffer
        self.stream: FakeStream | None = None
        self.opened: tuple[Any, int, int] | None = None
        self.latency: float | None = None

    def device_info(self, device: str | int | None) -> tuple[int, int]:
        return self.rate, self.channels

    def open(self, device: str | int | None, sample_rate: int, channels: int, latency: float | None = None):
        self.opened = (device, sample_rate, channels)
        self.latency = latency
        self.stream = FakeStream(channels, self.holds_buffer)
        return self.stream


class Speaker:
    """A context in which a thread plays the fake device's periods while its stream is started."""

    def __init__(self, backend: FakeBackend) -> None:
        self._backend = backend
        self.played: list[np.ndarray] = []
        self._done = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def __enter__(self) -> Speaker:
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self._done.set()
        self._thread.join()

    def _run(self) -> None:
        while not self._done.wait(0.001):
            stream = self._backend.stream
            if stream is not None and stream.state == "started":
                self.played.append(stream.period(1024))


@pytest.fixture
def no_watch(monkeypatch):
    """The Lines' watch looks only when a test calls ``look``: its counts are the test's to read."""
    monkeypatch.setattr(importlib.import_module("haybale_audio.io.lines"), "WATCH_SECONDS", 3600.0)


def _output(backend: FakeBackend, **kwargs: Any) -> DeviceOutput:
    return DeviceOutput(None, backend=backend, **kwargs)


def _block(value: float, channels: int = 1, frames: int = 256, rate: int = 48000) -> AudioBlock:
    return AudioBlock(np.full((channels, frames), value, dtype=np.float32), rate)


def _stream(backend: FakeBackend) -> FakeStream:
    assert backend.stream is not None
    return backend.stream


def _look(out: DeviceOutput) -> None:
    """Look at the Line's users as its watch does."""
    line = out.line
    assert line is not None
    line._look_at_users()


def test_fifo_returns_pushed_frames_in_order_across_chunks():
    fifo = FrameFifo(1, 100)
    fifo.push(np.arange(0, 5, dtype=np.float32)[None, :])
    fifo.push(np.arange(5, 8, dtype=np.float32)[None, :])
    np.testing.assert_array_equal(fifo.pop(6)[0], [0, 1, 2, 3, 4, 5])
    assert fifo.depth == 2


def test_fifo_pads_with_silence_and_counts_underruns():
    fifo = FrameFifo(1, 100)
    fifo.push(np.ones((1, 3), dtype=np.float32))
    np.testing.assert_array_equal(fifo.pop(5)[0], [1, 1, 1, 0, 0])
    assert fifo.underruns == 2


def test_fifo_drops_the_oldest_frames_when_full():
    fifo = FrameFifo(1, 4)
    fifo.push(np.arange(0, 3, dtype=np.float32)[None, :])
    fifo.push(np.arange(3, 6, dtype=np.float32)[None, :])
    assert fifo.overruns == 2
    np.testing.assert_array_equal(fifo.pop(4)[0], [2, 3, 4, 5])


def test_fit_repeats_mono_trims_extra_and_pads_missing_channels():
    mono = np.array([[1.0, 2.0]], dtype=np.float32)
    np.testing.assert_array_equal(fit(mono, 2), [[1, 2], [1, 2]])
    four = np.arange(8, dtype=np.float32).reshape(4, 2)
    np.testing.assert_array_equal(fit(four, 2), four[:2])
    two = np.ones((2, 2), dtype=np.float32)
    np.testing.assert_array_equal(fit(two, 3)[2], [0, 0])


def test_output_plays_nothing_until_its_ring_holds_the_prefill(no_watch):
    backend = FakeBackend()
    out = _output(backend, prefill_blocks=2)
    out.write(_block(0.5))
    stream = _stream(backend)
    assert stream.state == "started"
    assert out.target_frames == 512
    assert not stream.period(128).any(), "one of two prefill blocks is not enough"
    out.write(_block(0.5))
    out.write(_block(0.5))  # the converter's first block is short, so the prefill needs one more
    assert out.playing
    played = stream.period(256)
    assert played.shape == (256, 2)
    assert abs(played[0]).max() < 0.01, "playback fades in"
    assert np.allclose(played[-8:], 0.5, atol=0.1), "mono block plays on both channels"
    assert np.allclose(played[:, 0], played[:, 1])
    out.close()


def test_output_resamples_to_the_device_rate(no_watch):
    backend = FakeBackend(rate=44100, channels=2)
    out = _output(backend, prefill_blocks=64)
    for _ in range(40):
        out.write(_block(0.25, frames=480, rate=48000))
    assert backend.opened == (None, 44100, 2)
    assert out.sample_rate == 44100
    assert not out.playing
    expected = 40 * 480 * 44100 / 48000
    assert out.depth == pytest.approx(expected, rel=0.02)
    out.close()


def test_a_burst_is_kept_up_to_the_rings_room_and_the_rest_counted(no_watch):
    """After a hold the flow writes what it owes at once: the ring keeps what fits, a skip beyond."""
    from haybale_audio.io.device import RING_HEADROOM_BLOCKS
    from haybale_audio.io.lines import LINE_BLOCK

    backend = FakeBackend()
    out = _output(backend, prefill_blocks=2)
    for _ in range(3):
        out.write(_block(0.5))
    stream = _stream(backend)
    stream.period(256)
    assert out.dropped_frames == 0
    for _ in range(round(0.5 * 48000 / 256)):  # half a second at once
        out.write(_block(0.5))
    room = out.target_frames + RING_HEADROOM_BLOCKS * 256 + LINE_BLOCK
    assert out.dropped_frames > 0.5 * 48000 - room
    _look(out)
    assert out.depth == room, "the ring is full: playback runs that much later, not half a second"
    out.close()


def test_a_stereo_block_plays_on_the_first_two_of_eight_channels(no_watch):
    backend = FakeBackend(channels=8)
    out = _output(backend, prefill_blocks=1)
    for _ in range(3):
        out.write(_block(0.5, channels=2))
    played = _stream(backend).period(256)
    assert played.shape == (256, 8)
    assert np.allclose(played[-8:, :2], 0.5, atol=0.1)
    assert not played[:, 2:].any()
    out.close()


def _playing(backend: FakeBackend, **kwargs: Any) -> tuple[DeviceOutput, FakeStream]:
    out = _output(backend, **kwargs)
    while not out.playing:
        out.write(_block(0.5))
    return out, _stream(backend)


def test_a_ring_that_ran_dry_while_it_played_is_late(no_watch):
    out, stream = _playing(FakeBackend(), prefill_blocks=1)
    stream.period(64)  # the first period after it joined the sum may be short: no dropout
    _look(out)
    assert out.late == 0
    stream.period(out.depth + 100)  # 100 frames of silence
    out.write(_block(0.5))  # the flow is still there, only late
    _look(out)
    assert out.late == 1
    assert out.line is not None
    assert out.line.dropouts == 1, "the Line counts its users' dropouts"
    assert out.dropped_frames == 100, "the silence it played"
    assert out.stalls == 0
    out.close()


def test_a_ring_left_empty_with_nothing_written_stalls_and_starts_again(no_watch):
    from haybale_audio.io.device import STALL_LOOKS

    out, stream = _playing(FakeBackend(), prefill_blocks=1)
    _look(out)
    stream.period(4096)  # the flow stopped delivering
    for _ in range(STALL_LOOKS):
        _look(out)
    assert out.stalls == 1
    assert not out.playing, "out of the sum, until it holds its target again"
    assert not stream.period(256).any()
    while not out.playing:
        out.write(_block(0.5))
    played = stream.period(256)
    assert abs(played[0]).max() < 0.01, "it fades in again"
    out.close()


def test_a_device_whose_stream_failed_closes_its_line_and_the_next_write_takes_a_new_one(monkeypatch):
    monkeypatch.setattr(importlib.import_module("haybale_audio.io.device"), "MIN_RETRY_SECONDS", 0.0)
    monkeypatch.setattr(importlib.import_module("haybale_audio.io.lines"), "WATCH_SECONDS", 0.01)
    backend = FakeBackend()
    out = DeviceOutput(None, backend=backend)
    out.write(_block(0.1))
    stream = _stream(backend)
    stream.failure = "playing failed: device unplugged"
    line = out.line
    assert line is not None
    assert wait_until(lambda: line.closed)
    assert stream.state == "closed"
    out.write(_block(0.1))
    assert backend.stream is not stream, "the Line closed: a change of the Lines, tried again at once"
    out.close()


def test_device_menu_without_a_sound_system_is_the_default_alone(monkeypatch):
    monkeypatch.setitem(sys.modules, "sounddevice", None)  # makes the import raise ImportError
    assert device_options("output") == {"System default": "System default"}


@pytest.mark.integration
def test_node_plays_blocks_and_stops(graph_with_library_system, monkeypatch):
    mod = importlib.import_module("haybale_audio.nodes.device_out")
    backend = FakeBackend()
    monkeypatch.setattr(mod, "device_lines", lambda: own_lines(output_backend=backend))
    cls = mod.DeviceOutNode
    wrapper = make_node(graph_with_library_system, cls.class_identity.registry_key, position=(0, 0))
    node = wrapper.node
    assert isinstance(node, cls)

    write, stop = MagicMock(), MagicMock()
    write.control_pin, stop.control_pin = "write", "stop"
    assert node.worker(write, audio=_block(0.5)) == "next"
    assert backend.opened is not None
    assert backend.opened[0] is None, "an empty device setting is the default"
    assert node.ports["depth"].get_value() > 0
    assert node.worker(stop) is None
    assert backend.stream is not None
    assert backend.stream.state == "closed"
    assert node.ports["output.status"].get_value() == "Stopped"


@pytest.mark.parametrize(
    ("period", "prefill", "latency", "holds_buffer", "short"),
    [
        (1024, 2, None, False, True),
        (1024, 8, None, False, False),
        (1024, 2, 0.04, False, False),
        (2048, 2, 0.3, True, False),
    ],
    ids=["JACK, prefill 2", "JACK, prefill 8", "prefill 2 and a 40 ms Device Buffer", "blocking fallback"],
)
def test_a_target_that_cannot_hold_a_device_period_is_flagged(
    period, prefill, latency, holds_buffer, short, no_watch
):
    """The ring's target (and a fallback stream's own buffer) must hold a period and 20 ms (960 frames)."""
    backend = FakeBackend(holds_buffer=holds_buffer)
    out = _output(backend, prefill_blocks=prefill, latency=latency)
    out.write(_block(0.1))
    stream = _stream(backend)
    stream.latency = 0.3 if holds_buffer else 0.005
    assert not out.queue_short, "nothing measured before the first period"
    stream.period(period)
    assert out.period_frames == period
    assert out.queue_short is short
    out.close()


# --- PortAudio's blocking fallback, where haywire-audiocore has no wheel ------------------


class _BlockingStream:
    """sounddevice's blocking OutputStream: room for ``size`` frames, taken back by ``drain``."""

    latency = 0.0853

    def __init__(self, **kwargs: Any) -> None:
        self.kwargs = kwargs
        self.size = 4096
        self.queued = 0
        self.written: list[np.ndarray] = []
        self.started = False

    @property
    def write_available(self) -> int:
        return self.size - self.queued

    def write(self, data: np.ndarray) -> bool:
        self.written.append(data.copy())
        self.queued += len(data)
        return False

    def start(self) -> None:
        self.started = True

    def stop(self) -> None:
        self.started = False

    def close(self) -> None:
        pass


def test_the_blocking_fallback_holds_the_device_buffer_and_plays_the_sum(monkeypatch):
    from haybale_audio.io import portaudio_system
    from haybale_audio.io.portaudio_system import PortAudioOutputBackend

    opened: list[_BlockingStream] = []

    def output_stream(**kwargs: Any) -> _BlockingStream:
        opened.append(_BlockingStream(**kwargs))
        return opened[-1]

    sd = MagicMock()
    sd.OutputStream = output_stream
    monkeypatch.setitem(sys.modules, "sounddevice", sd)
    monkeypatch.setattr(portaudio_system, "rt_library", lambda: None)
    monkeypatch.setattr(portaudio_system, "_index", lambda device, kind: 0)
    monkeypatch.setattr(portaudio_system, "_extra_settings", lambda sd, index, kind: None)
    stream = PortAudioOutputBackend().open("Speakers", 48000, 2, latency=0.1)
    assert opened[0].kwargs["latency"] == 0.1, "PortAudio's own ring holds the Device Buffer"
    assert stream.holds_buffer
    assert stream.latency == pytest.approx(0.0853)
    rings = [stream.ring(1024), stream.ring(1024)]
    for ring, value in zip(rings, (0.25, 0.5), strict=True):
        ring.write(np.full((512, 2), value, dtype=np.float32))
        stream.play(ring)
    stream.start()
    assert wait_until(lambda: len(opened[0].written) >= 2)
    assert np.allclose(opened[0].written[0], 0.75), "the thread writes the sum of the rings"
    stream.stop()
    stream.close()


@pytest.mark.integration
def test_node_says_dropouts_until_it_plays_clean_for_the_hold_time(graph_with_library_system, monkeypatch):
    mod = importlib.import_module("haybale_audio.nodes.device_out")
    backend = FakeBackend()
    monkeypatch.setattr(mod, "device_lines", lambda: own_lines(output_backend=backend))
    late = [0]
    monkeypatch.setattr(mod, "output_dropouts", lambda out: {DEVICE_DRY: late[0]})
    node: Any = make_node(graph_with_library_system, mod.DeviceOutNode.class_identity.registry_key).node
    clock = [0.0]
    node.hb_dropouts = DropoutWatch(hold_s=10.0, clock=lambda: clock[0])
    write = MagicMock()
    write.control_pin = "write"
    node.worker(write, audio=_block(0.5))
    assert node.ports["output.status"].get_value().startswith("Playing · ")
    late[0] = 1
    node.hb_status_at = 0.0
    node.worker(write, audio=_block(0.5))
    assert node.ports["output.status"].get_value().startswith("Playing · "), "a single one"
    late[0] = 2
    node.hb_status_at = 0.0
    node.worker(write, audio=_block(0.5))
    assert node.ports["output.status"].get_value().startswith("Dropouts · ")
    clock[0] += 10.0
    node.hb_status_at = 0.0
    node.worker(write, audio=_block(0.5))
    assert node.ports["output.status"].get_value().startswith("Playing · ")
    node.hb_close()
