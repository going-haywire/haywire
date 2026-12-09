"""The C callbacks (``rt_streams``): the loader, the input stream and its Line, and the output mixer.

Against a fake PortAudio.

The fake PortAudio opens nothing: the test calls haywire-audiocore's real callback where PortAudio's
thread would, with the buffers and times PortAudio would hand it. Where the package is missing (a
platform without its wheel), the tests of the C path skip.
"""

from __future__ import annotations

import logging
import sys
import time
from typing import Any

import numpy as np
import pytest

from haybale_audio.io import rt_streams
from haybale_audio.io.lines import LINE_BLOCK, InputLine
from haybale_audio.io.rt_streams import RING_SECONDS, RtInput, RtLibrary, RtOutput, rt_library
from tests.wait import wait_until

pytestmark = pytest.mark.unit

RATE = 48000


@pytest.fixture(autouse=True)
def fresh_loader():
    """Each test loads the library itself: a test that makes the load fail must not leave it failed."""
    rt_library.cache_clear()
    yield
    rt_library.cache_clear()


@pytest.fixture
def rt() -> RtLibrary:
    pytest.importorskip("haywire_audiocore")
    loaded = rt_library()
    if loaded is None:
        pytest.skip("haywire-audiocore's library does not load here")
    return loaded


class FakePortAudioStream:
    """sounddevice's base stream: keeps the C callback and its user data, opens nothing."""

    def __init__(self, **kwargs: Any) -> None:
        self.kwargs = kwargs
        self.closed = False
        self.started = False
        self.latency = 0.0053

    def start(self) -> None:
        self.started = True

    def stop(self) -> None:
        self.started = False

    def close(self) -> None:
        self.closed = True


class FakeSounddevice:
    """The parts of ``sounddevice`` an ``RtInput`` uses."""

    def __init__(self, rt: RtLibrary) -> None:
        self._ffi = rt.ffi  # the user data is cast with it; any cffi instance casts a pointer
        self.opened: list[FakePortAudioStream] = []

    def _StreamBase(self, **kwargs: Any) -> FakePortAudioStream:  # sounddevice's name
        stream = FakePortAudioStream(**kwargs)
        self.opened.append(stream)
        return stream


class Device:
    """Calls the stream's C callback as PortAudio's thread does, one period at a time."""

    def __init__(self, rt: RtLibrary, stream: FakePortAudioStream, channels: int) -> None:
        self._rt = rt
        self._user_data = stream.kwargs["userdata"]
        self._callback = stream.kwargs["callback"]
        self._channels = channels
        self._times = rt.ffi.new("rt_pa_time_info *")
        self.adc = 10.0

    def period(self, value: float = 0.0, frames: int = 256, overflow: bool = False, skip: int = 0) -> None:
        """Deliver ``frames`` at ``value``, after ``skip`` frames the device never delivered."""
        self.adc += skip / RATE
        data = np.full((frames, self._channels), value, dtype=np.float32)
        self._times.inputBufferAdcTime = self.adc
        flags = 0x2 if overflow else 0  # paInputOverflow
        self._callback(
            self._rt.ffi.from_buffer(data), self._rt.ffi.NULL, frames, self._times, flags, self._user_data
        )
        self.adc += frames / RATE


def _open(rt: RtLibrary, channels: int = 2) -> tuple[RtInput, Device, list[tuple[np.ndarray, bool, int]]]:
    sd = FakeSounddevice(rt)
    blocks: list[tuple[np.ndarray, bool, int]] = []
    stream = RtInput(
        rt,
        sd,
        0,
        RATE,
        channels,
        LINE_BLOCK,
        lambda data, over, missed: blocks.append((data.copy(), over, missed)),
    )
    return stream, Device(rt, sd.opened[0], channels), blocks


# --- the loader -------------------------------------------------------------------


def test_the_library_loads_and_names_its_abi(rt):
    assert rt.lib.rt_abi_version() in rt_streams.KNOWN_ABI_VERSIONS
    assert rt_library() is rt, "loaded once"


def test_without_the_package_the_blocking_streams_run(monkeypatch, caplog):
    monkeypatch.setitem(sys.modules, "haywire_audiocore", None)  # makes the import raise ImportError
    with caplog.at_level(logging.INFO, logger=rt_streams.__name__):
        assert rt_library() is None
        assert rt_library() is None
    said = [r.getMessage() for r in caplog.records if r.name == rt_streams.__name__]
    assert len(said) == 1, "said once"
    assert said[0].startswith("Audio runs PortAudio's blocking streams")


def test_a_library_that_does_not_load_falls_back(monkeypatch):
    haywire_audiocore = pytest.importorskip("haywire_audiocore")

    def missing() -> str:
        raise OSError("haywire-audiocore's library is missing")

    monkeypatch.setattr(haywire_audiocore, "library_path", missing)
    assert rt_library() is None


def test_an_unknown_abi_falls_back(rt, monkeypatch):
    rt_library.cache_clear()
    monkeypatch.setattr(rt_streams, "KNOWN_ABI_VERSIONS", (999,))
    assert rt_library() is None


def test_the_backend_opens_the_c_callbacks_where_the_library_loads(rt, monkeypatch):
    from haybale_audio.io import portaudio_system
    from haybale_audio.io.portaudio_system import (
        BlockingInput,
        BlockingOutput,
        PortAudioInputBackend,
        PortAudioOutputBackend,
    )

    sd = FakeSounddevice(rt)
    sd.PortAudioError = RuntimeError  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "sounddevice", sd)
    monkeypatch.setattr(portaudio_system, "_index", lambda device, kind: 0)
    monkeypatch.setattr(portaudio_system, "_extra_settings", lambda sd, index, kind: None)
    stream = PortAudioInputBackend().open(None, RATE, 2, LINE_BLOCK, lambda *args: None)
    assert isinstance(stream, RtInput)
    assert stream.delivered == 0
    stream.close()
    assert sd.opened[0].closed
    output = PortAudioOutputBackend().open(None, RATE, 2)
    assert isinstance(output, RtOutput)
    assert sd.opened[1].kwargs["latency"] == "low", "the rings hold the Minimum latency"
    output.close()

    monkeypatch.setattr(portaudio_system, "rt_library", lambda: None)
    monkeypatch.setattr(sd, "InputStream", FakePortAudioStream, raising=False)
    monkeypatch.setattr(sd, "OutputStream", FakePortAudioStream, raising=False)
    other = PortAudioInputBackend().open(None, RATE, 2, LINE_BLOCK, lambda *args: None)
    assert isinstance(other, BlockingInput)
    other.close()
    blocking = PortAudioOutputBackend().open(None, RATE, 2, latency=0.08)
    assert isinstance(blocking, BlockingOutput)
    assert blocking.holds_buffer
    blocking.close()


# --- the stream -------------------------------------------------------------------


def test_blocks_reach_the_callback_with_what_the_device_delivered(rt):
    stream, device, blocks = _open(rt)
    stream.start()
    device.period(0.25)
    device.period(0.5)
    assert stream.drain() == 2 * LINE_BLOCK
    assert [round(float(b[0][0, 0]), 2) for b in blocks] == [0.25, 0.5]
    assert all(b[0].shape == (LINE_BLOCK, 2) for b in blocks)
    assert stream.delivered == 2 * LINE_BLOCK
    stream.close()


def test_device_periods_are_reblocked_to_the_lines_block(rt):
    stream, device, blocks = _open(rt)
    stream.start()
    device.period(frames=100)
    device.period(frames=100)
    assert stream.drain() == 0, "no whole block yet"
    device.period(frames=100)
    assert stream.drain() == LINE_BLOCK
    stream.close()


def test_adc_gaps_and_overflows_go_with_the_next_block(rt):
    stream, device, blocks = _open(rt)
    stream.start()
    device.period()
    device.period(skip=1024)  # four blocks never came (#344)
    device.period(overflow=True)
    stream.drain()
    assert [(over, missed) for _, over, missed in blocks] == [(True, 1024), (False, 0), (False, 0)]
    device.period()
    stream.drain()
    assert [(over, missed) for _, over, missed in blocks[3:]] == [(False, 0)], "counted once"
    stream.close()


def test_a_hold_longer_than_the_ring_is_counted_as_missed(rt):
    stream, device, blocks = _open(rt, channels=1)
    # Not started: the reader thread would drain the ring while the periods come, so what is
    # left and what is missed would depend on the machine's timing (#447). The fake device
    # calls the C callback all the same.
    ring = round(RING_SECONDS * RATE)
    periods = ring // 256 + 2  # two periods more than the ring holds, with no reader
    for _ in range(periods):
        device.period()
    assert stream.delivered == periods * 256, "the device delivered all of it"
    assert stream.drain() == ring
    assert blocks[0][2] == 512, "what found the ring full"
    assert sum(missed for _, _, missed in blocks) == 512
    stream.close()


def test_a_start_after_a_pause_forgets_what_the_ring_held(rt):
    stream, device, blocks = _open(rt)
    stream.start()
    device.period()
    stream.stop()
    stream.start()
    device.adc += 60.0  # the pause is no loss
    device.period(0.5)
    stream.drain()
    assert [(round(float(b[0][0, 0]), 1), b[2]) for b in blocks] == [(0.5, 0)]
    stream.close()


def test_the_reader_thread_hands_on_the_blocks(rt):
    stream, device, blocks = _open(rt)
    stream.start()
    for _ in range(4):
        device.period(0.25)
    assert wait_until(lambda: len(blocks) == 4)
    stream.stop()
    assert stream._reader is None, "stopped with the stream"
    stream.close()


def test_the_counters_keep_their_maxima_for_the_probe(rt):
    stream, device, _ = _open(rt)
    # Not started: the reader thread would empty the ring between the periods, so the high water
    # would depend on the machine's timing. The fake device calls the C callback all the same.
    device.period()
    device.period()
    assert stream.delivered == 512, "a look at the liveness count"
    counts = stream.counts()
    assert counts.callbacks == 2
    assert counts.ring_high_water == 512, "kept through the look"
    assert stream.counts().ring_high_water == 0, "taken by the probe"
    stream.close()


# --- the Line on it ------------------------------------------------------------------


class _Backend:
    def __init__(self, rt: RtLibrary) -> None:
        self.sd = FakeSounddevice(rt)
        self._rt = rt

    def device_info(self, device: Any) -> tuple[int, int]:
        return RATE, 2

    def open(self, device: Any, rate: int, channels: int, block: int, callback: Any) -> RtInput:
        return RtInput(self._rt, self.sd, 0, rate, channels, block, callback)


def test_a_line_on_the_c_callback_says_so_and_stays_alive_through_a_hold(rt):
    backend = _Backend(rt)
    line = InputLine(("input", None), backend, lambda: 0.0)
    line.open()
    try:
        assert line.c_callback
        stream = line._stream
        assert isinstance(stream, RtInput)
        device = Device(rt, backend.sd.opened[0], 2)
        stream._stop_reader()  # the interpreter is held: no block reaches the Line
        line._stop.set()  # the test looks in the watch's place
        assert line._thread is not None
        line._thread.join()
        line._note_delivered(stream, time.monotonic())
        device.period()
        later = time.monotonic() + 5.0
        line._note_delivered(stream, later)
        assert line._audio_at == later, "the device delivers, though no block reached Python"
        line._note_delivered(stream, later + 1.0)
        assert line._audio_at == later, "and not once it stops"
    finally:
        line.close()


# --- the output mixer ------------------------------------------------------------------


class Speaker:
    """Calls the output's C callback as PortAudio's thread does: one period, returned as played."""

    def __init__(self, rt: RtLibrary, stream: FakePortAudioStream, channels: int) -> None:
        self._rt = rt
        self._user_data = stream.kwargs["userdata"]
        self._callback = stream.kwargs["callback"]
        self._channels = channels
        self._times = rt.ffi.new("rt_pa_time_info *")

    def period(self, frames: int = 256) -> np.ndarray:
        out = np.full((frames, self._channels), np.nan, dtype=np.float32)
        played = self._rt.ffi.from_buffer(out)
        self._callback(self._rt.ffi.NULL, played, frames, self._times, 0, self._user_data)
        return out


def _output(rt: RtLibrary, channels: int = 2) -> tuple[RtOutput, Speaker]:
    sd = FakeSounddevice(rt)
    output = RtOutput(rt, sd, 0, RATE, channels)
    return output, Speaker(rt, sd.opened[0], channels)


def test_the_output_plays_the_sum_of_its_rings(rt):
    output, speaker = _output(rt)
    a, b = output.ring(1024), output.ring(1024)
    assert a.write(np.full((512, 2), 0.25, dtype=np.float32)) == 512
    assert b.write(np.full((256, 2), 0.5, dtype=np.float32)) == 256
    assert speaker.period().tolist() == np.zeros((256, 2)).tolist(), "nothing plays before play()"
    output.play(a)
    output.play(b)
    assert np.allclose(speaker.period(), 0.75)
    assert np.allclose(speaker.period(), 0.25), "b ran dry: a plays on"
    assert output.delivered == 768
    assert output.period_frames == 256
    counts = b.counts()
    assert (counts.fill, counts.dropped_frames, counts.ran_dry) == (0, 256, True)
    assert not b.counts().ran_dry, "said once"
    assert a.counts().fill == 0
    output.close()


def test_a_full_ring_takes_what_fits(rt):
    output, _ = _output(rt, channels=1)
    ring = output.ring(300)
    assert ring.write(np.zeros((256, 1), dtype=np.float32)) == 256
    assert ring.write(np.zeros((256, 1), dtype=np.float32)) == 44, "only the room left"
    output.close()


def test_a_paused_ring_stops_and_forgets_what_it_held(rt):
    output, speaker = _output(rt)
    ring = output.ring(1024)
    ring.write(np.full((512, 2), 0.5, dtype=np.float32))
    output.play(ring)
    speaker.period()
    output.pause(ring)
    assert np.allclose(speaker.period(), 0.0)
    assert ring.counts().fill == 0
    ring.write(np.full((256, 2), 0.25, dtype=np.float32))
    output.play(ring)
    assert np.allclose(speaker.period(), 0.25)
    output.close()


def test_a_dropped_ring_writes_nothing_and_close_frees_the_rest(rt):
    output, _ = _output(rt)
    gone, kept = output.ring(512), output.ring(512)
    output.play(gone)
    output.drop(gone)
    assert gone.write(np.zeros((256, 2), dtype=np.float32)) == 0
    output.close()
    assert kept.write(np.zeros((256, 2), dtype=np.float32)) == 0, "closed with its output"
    assert output.delivered == 0
