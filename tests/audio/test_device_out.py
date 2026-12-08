"""FrameFifo, channel fitting, DeviceOutput, its Line and the Device Out node, against a fake device."""

from __future__ import annotations

import importlib
import sys
import threading
import time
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


def test_the_ring_holds_the_prefill_and_the_device_buffer(no_watch):
    backend = FakeBackend()
    out = _output(backend, prefill_blocks=2, latency=0.01)
    out.write(_block(0.5))
    assert backend.latency == 0.01, "the Device Buffer is passed on to the device"
    assert out.target_frames == 2 * 256 + 480
    out.close()


def test_a_stream_that_holds_the_device_buffer_leaves_the_ring_the_prefill(no_watch):
    """PortAudio's blocking fallback holds the Device Buffer in its own ring."""
    out = _output(FakeBackend(holds_buffer=True), prefill_blocks=2, latency=0.1)
    out.write(_block(0.5))
    assert out.target_frames == 2 * 256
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


def test_output_limits_channels_to_the_device(no_watch):
    out = _output(FakeBackend(channels=2))
    out.write(_block(0.1, channels=6))
    assert out.channels == 2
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


def test_close_closes_the_stream_and_the_next_write_reopens(no_watch):
    backend = FakeBackend()
    out = _output(backend)
    out.write(_block(0.1))
    first = backend.stream
    out.close()
    assert first is not None
    assert first.state == "closed"
    out.write(_block(0.1))
    assert backend.stream is not first
    out.close()


def _playing(backend: FakeBackend, **kwargs: Any) -> tuple[DeviceOutput, FakeStream]:
    out = _output(backend, **kwargs)
    while not out.playing:
        out.write(_block(0.5))
    return out, _stream(backend)


def test_a_look_that_came_late_after_a_hold_does_not_steer_the_drift(no_watch, monkeypatch):
    """After a hold the device played on and the flow has not caught up: the fill reads low."""
    out, stream = _playing(FakeBackend(), prefill_blocks=4)
    monkeypatch.setattr(importlib.import_module("haybale_audio.io.lines"), "WATCH_SECONDS", 0.0)
    held = out.depth
    out._looked_at = time.monotonic() + 1.0  # the look comes on time
    _look(out)
    assert out._steer_fill == held
    stream.period(1024)  # the hold: the device played on, the flow wrote nothing
    out._looked_at = time.monotonic() - 1.0  # the look comes a second late
    _look(out)
    assert out.depth == held - 1024, "shown as it is"
    assert out._steer_fill == held, "but not steered on"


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


def test_a_device_that_takes_no_audio_is_silent_until_it_takes_again(monkeypatch):
    monkeypatch.setattr(importlib.import_module("haybale_audio.io.lines"), "NO_AUDIO_SECONDS", 0.2)
    monkeypatch.setattr(importlib.import_module("haybale_audio.io.lines"), "WATCH_SECONDS", 0.01)
    backend = FakeBackend()
    out = DeviceOutput(None, backend=backend)
    out.write(_block(0.1))
    stream = _stream(backend)
    line = out.line
    assert line is not None
    assert wait_until(lambda: line.silent), "no period played"
    assert not line.closed, "silent is not gone: it may play again"

    def playing() -> bool:
        stream.period(256)
        time.sleep(0.005)
        return not line.silent

    assert wait_until(playing)
    out.close()


def test_a_stream_the_sound_system_ended_drops_blocks_while_the_device_is_away(monkeypatch):
    from haywire.api import Refusal

    monkeypatch.setattr(importlib.import_module("haybale_audio.io.device"), "RETRY_SECONDS", 60.0)
    monkeypatch.setattr(importlib.import_module("haybale_audio.io.device"), "MIN_RETRY_SECONDS", 0.0)
    monkeypatch.setattr(importlib.import_module("haybale_audio.io.lines"), "WATCH_SECONDS", 0.01)
    present = [True]

    class _Unpluggable(FakeBackend):
        def device_info(self, device: str | int | None) -> tuple[int, int]:
            if not present[0]:
                raise Refusal("Cannot open the default output device: no such device. Is it plugged in?")
            return super().device_info(device)

    backend = _Unpluggable()
    out = DeviceOutput(None, backend=backend)
    out.write(_block(0.1))
    stream = _stream(backend)
    present[0] = False
    stream.failure = "the sound server stopped"
    assert wait_until(lambda: stream.state == "closed")
    out.write(_block(0.1))
    assert out.waiting == "Cannot open the default output device: no such device. Is it plugged in?"
    out.write(_block(0.1))
    assert out.dropped == 2, "dropped, not queued, while the device is away"
    assert not out.running
    out.close()


def _sounddevice(devices: list[dict[str, Any]], host_apis: list[str], default: int = 0) -> Any:
    sd = MagicMock()
    sd.query_devices.return_value = [{"hostapi": 0, "default_samplerate": 48000.0, **d} for d in devices]
    sd.query_hostapis.return_value = [
        {"name": name, "default_input_device": -1, "default_output_device": -1} for name in host_apis
    ]
    sd.default.device = [default, default]
    return sd


def test_device_menu_lists_each_device_once_with_what_it_delivers(monkeypatch):
    sd = _sounddevice(
        [
            {"name": "Speakers", "max_input_channels": 0, "max_output_channels": 2},
            {"name": "Microphone", "max_input_channels": 1, "max_output_channels": 0},
            {"name": "Speakers", "max_input_channels": 0, "max_output_channels": 2},
            {
                "name": "Interface",
                "max_input_channels": 8,
                "max_output_channels": 6,
                "default_samplerate": 96000.0,
            },
        ],
        ["Core Audio"],
    )
    monkeypatch.setitem(sys.modules, "sounddevice", sd)
    monkeypatch.setattr(sys, "platform", "darwin")
    assert device_options("output") == {
        "System default": "System default — 2 out · 48 kHz",
        "Speakers": "Speakers — 2 out · 48 kHz",
        "Interface": "Interface — 6 out · 96 kHz",
    }


def test_a_saved_device_no_longer_listed_stays_in_the_menu_marked(monkeypatch):
    sd = _sounddevice(
        [{"name": "Speakers", "max_input_channels": 0, "max_output_channels": 2}], ["Core Audio"]
    )
    monkeypatch.setitem(sys.modules, "sounddevice", sd)
    monkeypatch.setattr(sys, "platform", "darwin")
    options = device_options("output", "USB Headset")
    assert options["USB Headset"] == "USB Headset (not listed: may not work)"


def test_device_menu_without_a_sound_system_is_the_default_alone(monkeypatch):
    monkeypatch.setitem(sys.modules, "sounddevice", None)  # makes the import raise ImportError
    assert device_options("output") == {"System default": "System default"}


def test_invalid_prefill_is_rejected():
    with pytest.raises(ValueError, match="prefill_blocks"):
        DeviceOutput(None, prefill_blocks=0, backend=FakeBackend())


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


@pytest.mark.integration
def test_node_says_what_it_waits_for_while_its_device_is_away(graph_with_library_system, monkeypatch):
    from haywire.api import Refusal

    monkeypatch.setattr(importlib.import_module("haybale_audio.io.device"), "MIN_RETRY_SECONDS", 0.0)
    mod = importlib.import_module("haybale_audio.nodes.device_out")
    backend = FakeBackend()
    monkeypatch.setattr(mod, "device_lines", lambda: own_lines(output_backend=backend))
    cls = mod.DeviceOutNode
    node = make_node(graph_with_library_system, cls.class_identity.registry_key, position=(0, 0)).node
    assert isinstance(node, cls)
    write = MagicMock()
    write.control_pin = "write"
    node.worker(write, audio=_block(0.5))
    line = node.hb_output.line
    assert line is not None
    line.failure = "the sound server stopped"
    line.close()
    backend.device_info = MagicMock(  # type: ignore[method-assign]  # the device is gone from now on
        side_effect=Refusal("Cannot open the default output device: gone.")
    )
    node.hb_status_at = 0.0
    assert node.worker(write, audio=_block(0.5)) == "next", "the run goes on"
    assert node.ports["output.status"].get_value() == (
        "Waiting for the device: Cannot open the default output device: gone."
    )
    assert node.hb_output.dropped == 1, "counted, not shown"


def test_node_write_without_a_block_is_an_error(graph_with_library_system):
    mod = importlib.import_module("haybale_audio.nodes.device_out")
    wrapper = make_node(
        graph_with_library_system, mod.DeviceOutNode.class_identity.registry_key, position=(0, 0)
    )
    ctx = MagicMock()
    ctx.control_pin = "write"
    with pytest.raises(ValueError, match="audio block"):
        wrapper.node.worker(ctx)


@pytest.mark.parametrize("ppm", [100, -100, 500], ids=["input fast", "input slow", "input 500 ppm fast"])
def test_output_absorbs_an_input_device_clock_offset(ppm, no_watch):
    """An input device's blocks played by an output device on its own clock, as spike S9: the
    ring stays near its target, with no dropout once playing, by the drift controller alone.
    """
    n, rate, prefill = 256, 48000, 8
    backend = FakeBackend(rate=rate)
    out = _output(backend, prefill_blocks=prefill)
    out.write(AudioBlock.silence(1, n, rate))
    stream = _stream(backend)
    input_clock = n / (rate * (1 + ppm * 1e-6))
    depths = []
    look_every = round(0.1 * rate / n)  # the Line's watch
    for tick in range(1, int(300 * rate / n)):  # five minutes of device periods
        while input_clock <= tick * n / rate:
            out.write(AudioBlock.silence(1, n, rate))
            input_clock += n / (rate * (1 + ppm * 1e-6))
        if out.playing:
            stream.period(n)
        if tick % look_every == 0:
            _look(out)
            if out.playing:
                depths.append(out.depth)
    assert depths
    assert out.stalls == 0, "no dropout once playing"
    assert out.late == 0
    assert out.dropped_frames == 0
    tail = depths[-int(60 * rate / n / look_every) :]
    target = n * prefill
    # Without the controller, 100 ppm over five minutes moves the ring by 1440 frames, past these.
    assert max(tail) < 1.5 * target, "the ring holds near its target"
    assert min(tail) > 0.5 * target, "the ring holds near its target"
    out.close()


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


def test_status_shows_what_plays_and_its_latency(no_watch):
    """The latency is what the ring holds (492 frames, 10.25 ms) and the device's own (5 ms)."""
    status_text = importlib.import_module("haybale_audio.nodes.device_out").status_text
    backend = FakeBackend()
    out = _output(backend, prefill_blocks=4)
    out.write(_block(0.1, frames=512))
    assert out.depth == 492, "the converter's first block is short"
    assert status_text(out) == "Playing · 2 ch · 48 kHz · 15 ms"
    assert status_text(out, DEVICE_DRY) == "Dropouts · 2 ch · 48 kHz · 15 ms"
    out.close()


def test_status_while_the_device_is_not_there_says_what_it_waits_for():
    status_text = importlib.import_module("haybale_audio.nodes.device_out").status_text
    out = _output(FakeBackend())
    out.waiting = "Headset is not plugged in."
    assert status_text(out) == "Waiting for the device: Headset is not plugged in."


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


@pytest.mark.integration
def test_node_counters_setting_follows_its_counts_and_can_be_promoted(
    graph_with_library_system, monkeypatch
):
    from haywire.core.settings import Promotable
    from haywire.core.types.enums import PortType

    mod = importlib.import_module("haybale_audio.nodes.device_out")
    backend = FakeBackend()
    monkeypatch.setattr(mod, "device_lines", lambda: own_lines(output_backend=backend))
    node: Any = make_node(graph_with_library_system, mod.DeviceOutNode.class_identity.registry_key).node
    field = type(node.output).__dict__["counters"]
    assert field._promotable == Promotable.OUTLET | Promotable.CONFIG
    node.output._promote("counters", PortType.OUTLET)
    write = MagicMock()
    write.control_pin = "write"
    node.worker(write, audio=_block(0.5))
    assert node.output.counters == "stalls=0 late=0 dropped_frames=0 dropped_blocks=0"
    assert node.ports[field.storage_key].get_value() == node.output.counters, "the outlet shares it"
    node.hb_output.late += 1
    node.hb_status_at = 0.0
    node.worker(write, audio=_block(0.5))
    assert node.output.counters == "stalls=0 late=1 dropped_frames=0 dropped_blocks=0"
    node.hb_close()
