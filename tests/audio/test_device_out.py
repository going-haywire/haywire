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
from haybale_audio.manager.dropouts import DEVICE_DRY, DropoutWatch
from haybale_audio.value import AudioBlock
from tests.conftest import make_node
from tests.wait import wait_until

pytestmark = pytest.mark.unit


class FakeStream:
    def __init__(self) -> None:
        self.state = "open"
        self.written: list[np.ndarray] = []
        self.underflow = False
        self.size = 4800
        self.queued = 0  # frames the device holds; a test sets it to model a filled device buffer
        self.fail: Exception | None = None
        self.failure: str | None = None

    def start(self) -> None:
        self.state = "started"

    def stop(self) -> None:
        self.state = "stopped"

    def close(self) -> None:
        self.state = "closed"

    @property
    def buffer_frames(self) -> int:
        return self.size

    @property
    def write_available(self) -> int:
        return self.size - self.queued

    def write(self, data: np.ndarray) -> bool:
        if self.fail is not None:
            raise self.fail
        self.written.append(data.copy())
        time.sleep(0.001)  # a device takes time to consume what it is given
        return self.underflow


class FakeBackend:
    def __init__(self, rate: int = 48000, channels: int = 2) -> None:
        self.rate, self.channels = rate, channels
        self.stream: FakeStream | None = None
        self.opened: tuple[Any, int, int] | None = None
        self.latency: float | None = None

    def device_info(self, device: str | int | None) -> tuple[int, int]:
        return self.rate, self.channels

    def open(self, device: str | int | None, sample_rate: int, channels: int, latency: float | None = None):
        self.opened = (device, sample_rate, channels)
        self.latency = latency
        self.stream = FakeStream()
        return self.stream


def _output(backend: FakeBackend, **kwargs: Any) -> DeviceOutput:
    """An output that the test drives with ``render``."""
    return DeviceOutput(None, backend=backend, threaded=False, **kwargs)


def _block(value: float, channels: int = 1, frames: int = 256, rate: int = 48000) -> AudioBlock:
    return AudioBlock(np.full((channels, frames), value, dtype=np.float32), rate)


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


def test_output_is_silent_until_the_prefill_is_queued():
    backend = FakeBackend()
    out = _output(backend, prefill_blocks=2)
    out.write(_block(0.5))
    assert backend.stream is not None
    assert backend.stream.state == "started"
    assert not out.render(128).any(), "one of two prefill blocks is not enough"
    out.write(_block(0.5))
    out.write(_block(0.5))  # the converter's first block is short, so the prefill needs one more
    played = out.render(256)
    assert played.shape == (256, 2)
    assert abs(played[0]).max() < 0.01, "playback fades in"
    assert np.allclose(played[-8:], 0.5, atol=0.1), "mono block plays on both channels"
    assert np.allclose(played[:, 0], played[:, 1])


def test_output_restarts_after_an_underrun():
    out = _output(FakeBackend(), prefill_blocks=1)
    out.write(_block(0.5))
    out.write(_block(0.5))
    out.render(256)
    out.render(256)  # the queue holds 236 of these 256 frames
    assert out.underruns == 1
    out.write(_block(0.5))
    assert out.render(64).any(), "playback resumes once the prefill is back"


def test_output_resamples_to_the_device_rate():
    backend = FakeBackend(rate=44100, channels=2)
    out = _output(backend, prefill_blocks=4)
    for _ in range(40):
        out.write(_block(0.25, frames=480, rate=48000))
    assert backend.opened == (None, 44100, 2)
    assert out.sample_rate == 44100
    expected = 40 * 480 * 44100 / 48000
    assert out.depth + out.overruns == pytest.approx(expected, rel=0.02)


def test_output_keeps_a_burst_of_late_input():
    """The input caught up after a hold: the burst stays queued, it is not trimmed (#429)."""
    out = _output(FakeBackend(), prefill_blocks=2)
    for _ in range(3):
        out.write(_block(0.5))
    out.render(256)
    for _ in range(round(0.5 * 48000 / 256)):  # half a second at once
        out.write(_block(0.5))
    assert out.overruns == 0, "a burst the queue holds is not dropped"
    assert out.queue_ms > 400, "the burst plays late, without a skip"


def test_output_counts_what_a_full_queue_drops_as_overruns():
    """dropped_frames still moves: a burst longer than the queue holds drops its oldest frames."""
    out = _output(FakeBackend(), prefill_blocks=2)
    for _ in range(3):
        out.write(_block(0.5))
    out.render(256)
    for _ in range(round(2 * 48000 / 256)):  # two seconds at once, beyond the queue's second
        out.write(_block(0.5))
    assert out.overruns > 0.5 * 48000
    assert out.queue_ms <= 1000, "the queue holds at most a second"


def test_output_limits_channels_to_the_device():
    out = _output(FakeBackend(channels=2))
    out.write(_block(0.1, channels=6))
    assert out.channels == 2


def test_close_stops_the_stream_and_the_next_write_reopens():
    backend = FakeBackend()
    out = _output(backend)
    out.write(_block(0.1))
    first = backend.stream
    out.close()
    assert first is not None
    assert first.state == "closed"
    out.write(_block(0.1))
    assert backend.stream is not first


def test_the_device_buffer_is_passed_on_to_the_device():
    backend = FakeBackend()
    _output(backend, latency=0.1).write(_block(0.1))
    assert backend.latency == 0.1


class _StopEvent(threading.Event):
    """The feeder's stop event; ``waited`` is set once the feeder waits for late audio."""

    def __init__(self) -> None:
        super().__init__()
        self.waited = threading.Event()

    def wait(self, timeout=None):
        self.waited.set()
        return super().wait(timeout)


def test_a_thread_feeds_the_device_until_closed():
    backend = FakeBackend()
    out = DeviceOutput(None, prefill_blocks=1, backend=backend)
    for _ in range(4):
        out.write(_block(0.5))
    stream = backend.stream
    assert stream is not None
    assert wait_until(lambda: len(stream.written) > 5), "the thread keeps writing, silence included"
    assert all(chunk.shape == (256, 2) for chunk in stream.written)
    assert any(np.allclose(chunk[-8:], 0.5, atol=0.1) for chunk in stream.written), "the audio reaches it"
    out.close()
    count = len(stream.written)
    time.sleep(0.05)
    assert len(stream.written) == count, "no write after close"


class _LateUser:
    """A user that plays, whose audio is late while ``is_late``."""

    playing = True

    def __init__(self) -> None:
        self.is_late = True

    def pull(self, frames: int) -> np.ndarray | None:
        return None

    def late(self, frames: int) -> bool:
        return self.is_late


def test_late_audio_is_waited_for_while_the_device_still_holds_some():
    from haybale_audio.io.lines import OutputLine

    backend = FakeBackend()
    line = OutputLine(("output", None), backend, lambda: 0.0)
    line.open()
    stop = line._stop = _StopEvent()  # the feeder reads it at every turn
    stream = backend.stream
    assert stream is not None
    stream.queued = 3000  # the device holds plenty
    user = _LateUser()
    line.add_user(user)
    assert stop.waited.wait(10), "the feeder waits for the late audio"
    count = len(stream.written)
    time.sleep(0.1)  # nothing marks a write that should not happen: give one time to show
    assert len(stream.written) == count, "no silence is written while the device can bridge the gap"
    stream.queued = 0
    assert wait_until(lambda: len(stream.written) > count), "silence is written once the device runs low"
    line.close()


def test_a_user_that_does_not_play_is_never_late():
    """Waiting for it would starve the users that play: before its prefill, or after it ran dry."""
    out = _output(FakeBackend(), prefill_blocks=4)
    out.write(_block(0.1))
    assert not out.playing
    assert not out.late(256), "before its prefill"
    for _ in range(4):
        out.write(_block(0.1))
    out.render(256)
    assert out.playing
    out.render(out.depth + 256)  # runs dry
    assert not out.playing
    assert not out.late(256), "after its queue ran dry"


def test_a_write_after_which_the_device_ran_dry_while_audio_played_is_counted():
    backend = FakeBackend()
    out = DeviceOutput(None, prefill_blocks=4, backend=backend)
    out.write(_block(0.1))
    stream = backend.stream
    assert stream is not None
    stream.underflow = True
    assert wait_until(lambda: len(stream.written) > 4)
    assert out.late_writes == 0, "before the prefill is queued the device plays silence on purpose"
    for _ in range(4):  # the prefill, with the resampler's delay
        out.write(_block(0.1))
    assert wait_until(lambda: out.late_writes > 0)
    out.close()


def test_a_failing_device_closes_its_line_and_the_next_write_takes_a_new_one(monkeypatch):
    monkeypatch.setattr(importlib.import_module("haybale_audio.io.device"), "MIN_RETRY_SECONDS", 0.0)
    backend = FakeBackend()
    out = DeviceOutput(None, backend=backend)
    out.write(_block(0.1))
    stream = backend.stream
    assert stream is not None
    stream.fail = OSError("device unplugged")
    line = out.line
    assert line is not None
    assert wait_until(lambda: line.closed)
    assert stream.state == "closed"
    out.write(_block(0.1))
    assert backend.stream is not stream, "the Line closed: a change of the Lines, tried again at once"
    out.close()


def test_a_device_that_takes_no_audio_is_silent_until_it_takes_again(monkeypatch):
    monkeypatch.setattr(importlib.import_module("haybale_audio.io.lines"), "NO_AUDIO_SECONDS", 0.2)
    backend = FakeBackend()
    out = DeviceOutput(None, backend=backend)
    out.write(_block(0.1))
    stream = backend.stream
    assert stream is not None
    line = out.line
    assert line is not None
    stream.queued = stream.size  # full, and it never plays
    assert wait_until(lambda: line.silent)
    assert not line.closed, "silent is not gone: it may play again"
    stream.queued = 0
    assert wait_until(lambda: not line.silent)
    out.close()


def test_a_stream_the_sound_system_ended_drops_blocks_while_the_device_is_away(monkeypatch):
    from haywire.api import Refusal

    monkeypatch.setattr(importlib.import_module("haybale_audio.io.device"), "RETRY_SECONDS", 60.0)
    monkeypatch.setattr(importlib.import_module("haybale_audio.io.device"), "MIN_RETRY_SECONDS", 0.0)
    present = [True]

    class _Unpluggable(FakeBackend):
        def device_info(self, device: str | int | None) -> tuple[int, int]:
            if not present[0]:
                raise Refusal("Cannot open the default output device: no such device. Is it plugged in?")
            return super().device_info(device)

    backend = _Unpluggable()
    out = DeviceOutput(None, backend=backend)
    out.write(_block(0.1))
    stream = backend.stream
    assert stream is not None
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
    monkeypatch.setattr(mod, "device_lines", lambda: own_lines(output_backend=backend, threaded=False))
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
    monkeypatch.setattr(mod, "device_lines", lambda: own_lines(output_backend=backend, threaded=False))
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
def test_output_absorbs_an_input_device_clock_offset(ppm):
    """An input device's blocks played by an output device on its own clock, as spike S9: the
    queue stays bounded, with no stall once playing, by the drift controller alone.
    """
    n, rate, prefill = 256, 48000, 8
    out = _output(FakeBackend(rate=rate), prefill_blocks=prefill)
    input_clock, primed = 0.0, False
    depths = []
    for tick in range(1, int(300 * rate / n)):  # five minutes of output blocks
        while input_clock <= tick * n / rate:
            out.write(AudioBlock.silence(1, n, rate))
            input_clock += n / (rate * (1 + ppm * 1e-6))
        out.render(n)
        primed = primed or out._buffer is not None and out._buffer.playing
        if primed:
            depths.append(out.depth)
    assert primed
    assert out.underruns == 0, "no stall once playing"
    assert out.overruns == 0
    tail = depths[-int(60 * rate / n) :]
    target = n * prefill
    # Without the controller, 100 ppm over five minutes moves the queue by 1440 frames, past these.
    assert max(tail) < 1.5 * target, "the queue holds near its target"
    assert min(tail) > 0.5 * target, "the queue holds near its target"


class _PeriodStream(FakeStream):
    """A device that takes ``period`` frames at once, every period; it reports a buffer of ``size``.

    Its room can exceed ``size`` by up to a period, as PortAudio's JACK ring does under PipeWire.
    """

    def __init__(self, period: int, size: int) -> None:
        super().__init__()
        self.period, self.size = period, size
        self._room = size
        self._lock = threading.Lock()
        self._stop = threading.Event()
        threading.Thread(target=self._clock, daemon=True).start()

    def _clock(self) -> None:
        while not self._stop.wait(self.period / 48000):  # a period at a time, in real time
            with self._lock:
                self._room = min(max(self.size, self.period), self._room + self.period)

    @property
    def write_available(self) -> int:
        with self._lock:
            return self._room

    def write(self, data: np.ndarray) -> bool:
        with self._lock:
            self._room -= data.shape[0]
        self.written.append(data)
        return False

    def close(self) -> None:
        self._stop.set()
        super().close()


class _PeriodBackend(FakeBackend):
    def __init__(self, period: int, size: int) -> None:
        super().__init__()
        self.period, self.size = period, size

    def open(self, device: str | int | None, sample_rate: int, channels: int, latency: float | None = None):
        self.opened = (device, sample_rate, channels)
        self.stream = _PeriodStream(self.period, self.size)
        return self.stream


def _measured_period(out: DeviceOutput, period: int) -> bool:
    """Feed ``out`` 256-frame blocks in real time, as a flow does, until it has measured ``period``."""
    started = time.monotonic()
    written = 0
    while time.monotonic() - started < 10:
        while written * 256 / 48000 < time.monotonic() - started + 0.01:
            out.write(_block(0.1))
            written += 1
        if out.period_frames == period:
            return True
        time.sleep(0.002)
    return False


@pytest.mark.parametrize(
    ("period", "size", "prefill", "short"),
    [(1024, 512, 2, True), (1024, 512, 8, False), (2048, 14400, 2, False)],
    ids=["JACK, prefill 2", "JACK, prefill 8", "ALSA's 300 ms buffer, prefill 2"],
)
def test_the_device_period_is_measured_and_a_too_small_prefill_flagged(period, size, prefill, short):
    """The queue (prefill × 256) and the device's buffer must hold a period and 20 ms (960 frames)."""
    out = DeviceOutput(None, prefill_blocks=prefill, backend=_PeriodBackend(period=period, size=size))
    assert _measured_period(out, period), "the frames the device takes at once"
    assert out.queue_short is short
    out.close()


def test_status_shows_what_plays_and_its_latency():
    """The latency is the queue (one block, 5 ms) and the device's buffer (4800 frames, 100 ms)."""
    status_text = importlib.import_module("haybale_audio.nodes.device_out").status_text
    out = _output(FakeBackend())
    out.write(_block(0.1))
    assert status_text(out) == "Playing · 2 ch · 48 kHz · 105 ms"
    assert status_text(out, DEVICE_DRY) == "Dropouts · 2 ch · 48 kHz · 105 ms"
    out.close()


def test_status_while_the_device_is_not_there_says_what_it_waits_for():
    status_text = importlib.import_module("haybale_audio.nodes.device_out").status_text
    out = _output(FakeBackend())
    out.waiting = "Headset is not plugged in."
    assert status_text(out) == "Waiting for the device: Headset is not plugged in."


# --- the latency asked of PortAudio (#342) ------------------------------------------------


def test_core_audio_is_asked_for_a_quarter_of_the_device_buffer():
    """Core Audio's blocking output adds a ring of three or more device buffers: a quarter in all."""
    from haybale_audio.io.portaudio_system import asked_latency

    assert asked_latency(0.3, "darwin") == pytest.approx(0.075)
    assert asked_latency(0.04, "darwin") == pytest.approx(0.01)


def test_core_audio_is_asked_for_enough_that_its_ring_holds_four_writes():
    from haybale_audio.io.portaudio_system import asked_latency

    assert asked_latency(0.02, "darwin") == pytest.approx(0.006)


def test_other_host_apis_and_the_device_default_are_asked_as_set():
    from haybale_audio.io.portaudio_system import asked_latency

    assert asked_latency(0.02, "linux") == pytest.approx(0.02)
    assert asked_latency(0.02, "win32") == pytest.approx(0.02)
    assert asked_latency(None, "darwin") == "high"


def test_the_output_opens_with_the_latency_asked(monkeypatch):
    from haybale_audio.io.portaudio_system import PortAudioOutputBackend

    opened: list[Any] = []

    class OutputStream:
        latency = 0.0253

        def __init__(self, **kwargs: Any) -> None:
            opened.append(kwargs["latency"])

    sd = MagicMock()
    sd.OutputStream = OutputStream
    monkeypatch.setitem(sys.modules, "sounddevice", sd)
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr("haybale_audio.io.portaudio_system._index", lambda device, kind: 0)
    monkeypatch.setattr("haybale_audio.io.portaudio_system._extra_settings", lambda sd, index, kind: None)
    stream = PortAudioOutputBackend().open("Speakers", 48000, 2, latency=0.1)
    assert opened == [pytest.approx(0.025)]
    assert stream.buffer_frames == 1214, "what the device holds is what PortAudio reports, ring and all"


@pytest.mark.integration
def test_node_says_dropouts_until_it_plays_clean_for_the_hold_time(graph_with_library_system, monkeypatch):
    mod = importlib.import_module("haybale_audio.nodes.device_out")
    backend = FakeBackend()
    monkeypatch.setattr(mod, "device_lines", lambda: own_lines(output_backend=backend, threaded=False))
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
    monkeypatch.setattr(mod, "device_lines", lambda: own_lines(output_backend=backend, threaded=False))
    node: Any = make_node(graph_with_library_system, mod.DeviceOutNode.class_identity.registry_key).node
    field = type(node.output).__dict__["counters"]
    assert field._promotable == Promotable.OUTLET | Promotable.CONFIG
    node.output._promote("counters", PortType.OUTLET)
    write = MagicMock()
    write.control_pin = "write"
    node.worker(write, audio=_block(0.5))
    assert node.output.counters == "stalls=0 late=0 dropped_frames=0 dropped_blocks=0"
    assert node.ports[field.storage_key].get_value() == node.output.counters, "the outlet shares it"
    node.hb_output.line.late_writes += 1
    node.hb_status_at = 0.0
    node.worker(write, audio=_block(0.5))
    assert node.output.counters == "stalls=0 late=1 dropped_frames=0 dropped_blocks=0"
    node.hb_close()
