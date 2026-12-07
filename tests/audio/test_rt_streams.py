"""The C callbacks (``rt_streams``): loader, input and output streams, their Lines, on a fake PortAudio.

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
from haybale_audio.io.lines import LINE_BLOCK, InputLine, OutputLine
from haybale_audio.io.rt_streams import (
    OUTPUT_BLOCK,
    RING_SECONDS,
    RtInput,
    RtLibrary,
    RtOutput,
    rt_library,
)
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

    def __init__(self, device_latency: float = 0.0053, **kwargs: Any) -> None:
        self.kwargs = kwargs
        self.closed = False
        self.started = False
        self.latency = device_latency

    def start(self) -> None:
        self.started = True

    def stop(self) -> None:
        self.started = False

    def close(self) -> None:
        self.closed = True


class FakeSounddevice:
    """The parts of ``sounddevice`` an ``RtInput`` uses."""

    def __init__(self, rt: RtLibrary, device_latency: float = 0.0053) -> None:
        self._ffi = rt.ffi  # the user data is cast with it; any cffi instance casts a pointer
        self._device_latency = device_latency  # what PortAudio reports as the stream's latency
        self.opened: list[FakePortAudioStream] = []

    def _StreamBase(self, **kwargs: Any) -> FakePortAudioStream:  # sounddevice's name
        stream = FakePortAudioStream(device_latency=self._device_latency, **kwargs)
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


def test_without_the_package_the_python_callbacks_run(monkeypatch, caplog):
    monkeypatch.setitem(sys.modules, "haywire_audiocore", None)  # makes the import raise ImportError
    with caplog.at_level(logging.INFO, logger=rt_streams.__name__):
        assert rt_library() is None
        assert rt_library() is None
    said = [r.getMessage() for r in caplog.records if r.name == rt_streams.__name__]
    assert len(said) == 1, "said once"
    assert said[0].startswith("Audio runs Python callbacks")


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


def test_the_backend_opens_the_c_callback_unless_asked_for_python(rt, monkeypatch):
    from haybale_audio.io import portaudio_system
    from haybale_audio.io.portaudio_system import PortAudioInputBackend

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

    python = PortAudioInputBackend(python_callbacks=True)
    monkeypatch.setattr(sd, "InputStream", FakePortAudioStream, raising=False)
    other = python.open(None, RATE, 2, LINE_BLOCK, lambda *args: None)
    assert not isinstance(other, RtInput)
    assert other.delivered is None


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
    stream.start()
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
    stream.start()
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


# --- the output stream ----------------------------------------------------------------


class Speaker:
    """Calls an output stream's C callback as PortAudio's thread does, one period at a time."""

    def __init__(self, rt: RtLibrary, stream: FakePortAudioStream, channels: int) -> None:
        self._rt = rt
        self._user_data = stream.kwargs["userdata"]
        self._callback = stream.kwargs["callback"]
        self._channels = channels
        self._times = rt.ffi.new("rt_pa_time_info *")

    def period(self, frames: int = OUTPUT_BLOCK, underflow: bool = False) -> np.ndarray:
        """Take ``frames`` from the stream; return what the device plays."""
        out = np.full((frames, self._channels), np.nan, dtype=np.float32)
        flags = 0x4 if underflow else 0  # paOutputUnderflow
        self._callback(
            self._rt.ffi.NULL, self._rt.ffi.from_buffer(out), frames, self._times, flags, self._user_data
        )
        return out


def _open_output(
    rt: RtLibrary, latency: float | None = 0.02, channels: int = 2
) -> tuple[RtOutput, Speaker, FakePortAudioStream]:
    sd = FakeSounddevice(rt)
    stream = RtOutput(rt, sd, 0, RATE, channels, latency)
    return stream, Speaker(rt, sd.opened[0], channels), sd.opened[0]


def test_the_backend_opens_the_c_output_unless_asked_for_python(rt, monkeypatch):
    from haybale_audio.io import portaudio_system
    from haybale_audio.io.portaudio_system import PortAudioOutputBackend

    sd = FakeSounddevice(rt)
    sd.PortAudioError = RuntimeError  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "sounddevice", sd)
    monkeypatch.setattr(portaudio_system, "_index", lambda device, kind: 0)
    monkeypatch.setattr(portaudio_system, "_extra_settings", lambda sd, index, kind: None)
    stream = PortAudioOutputBackend().open(None, RATE, 2, 0.02)
    assert isinstance(stream, RtOutput)
    assert stream.delivered == 0
    opened = sd.opened[0].kwargs
    assert (opened["kind"], opened["latency"], opened["blocksize"]) == ("output", "low", OUTPUT_BLOCK)
    stream.close()
    assert sd.opened[0].closed

    def blocking(**kwargs: Any) -> FakePortAudioStream:
        stream = FakePortAudioStream(**kwargs)
        sd.opened.append(stream)
        return stream

    monkeypatch.setattr(sd, "OutputStream", blocking, raising=False)
    other = PortAudioOutputBackend(python_callbacks=True).open(None, RATE, 2, 0.02)
    assert not isinstance(other, RtOutput)
    assert other.delivered is None
    assert sd.opened[-1].kwargs["latency"] == portaudio_system.asked_latency(0.02, sys.platform), (
        "the Python path asks as before (#342)"
    )


def test_the_ring_holds_the_device_buffer(rt):
    stream, _, device = _open_output(rt, latency=0.02)
    assert stream.write_available == 960, "20 ms at 48 kHz"
    assert stream.buffer_frames == 960, "the ring alone: the feeder measures the device against it"
    stream.close()
    short, _, device = _open_output(rt, latency=0.001)
    assert short.write_available == 2 * OUTPUT_BLOCK, "at least two periods"
    short.close()
    default, _, device = _open_output(rt, latency=None)
    assert device.kwargs["latency"] == "high", "the device's default buffer"
    assert default.write_available == 2 * OUTPUT_BLOCK
    default.close()


def test_the_device_plays_what_was_written_then_zeros_and_says_it_ran_dry(rt):
    stream, speaker, _ = _open_output(rt)
    stream.start()
    assert not stream.write(np.full((OUTPUT_BLOCK, 2), 0.5, dtype=np.float32))
    assert stream.write_available == 960 - OUTPUT_BLOCK
    played = speaker.period()
    assert np.all(played == 0.5)
    assert stream.write_available == 960, "the room grows by the period the device took"
    assert stream.delivered == OUTPUT_BLOCK
    played = speaker.period()
    assert np.all(played == 0.0), "zeros, never what played before"
    assert stream.write(np.zeros((OUTPUT_BLOCK, 2), dtype=np.float32)), "ran dry after something played"
    assert not stream.write(np.zeros((OUTPUT_BLOCK, 2), dtype=np.float32)), "said once"
    stream.close()


def test_silence_before_anything_played_is_not_running_dry(rt):
    stream, speaker, _ = _open_output(rt)
    stream.start()
    speaker.period()
    assert not stream.write(np.zeros((OUTPUT_BLOCK, 2), dtype=np.float32))
    stream.close()


def test_a_full_ring_takes_no_more(rt):
    stream, speaker, _ = _open_output(rt)
    stream.start()
    stream.write(np.full((2000, 2), 0.25, dtype=np.float32))
    assert stream.write_available == 0
    for _ in range(3):
        assert np.all(speaker.period() == 0.25)
    assert stream.write_available == 3 * OUTPUT_BLOCK
    stream.close()


def test_an_output_start_after_a_pause_forgets_what_the_ring_held(rt):
    stream, speaker, _ = _open_output(rt)
    stream.start()
    stream.write(np.full((OUTPUT_BLOCK, 2), 0.5, dtype=np.float32))
    stream.stop()
    stream.start()
    assert stream.write_available == 960
    assert np.all(speaker.period() == 0.0)
    assert not stream.write(np.zeros((OUTPUT_BLOCK, 2), dtype=np.float32)), "nothing played yet"
    stream.close()


def test_device_underflows_and_the_callbacks_cost_are_counted(rt):
    stream, speaker, _ = _open_output(rt)
    stream.start()
    speaker.period(underflow=True)
    counts = stream.counts()
    assert (counts.overflows, counts.callbacks, counts.period_frames) == (1, 1, OUTPUT_BLOCK)
    stream.close()


class _OutputBackend:
    def __init__(self, rt: RtLibrary, device_latency: float = 0.0053) -> None:
        self.sd = FakeSounddevice(rt, device_latency)
        self._rt = rt

    def device_info(self, device: Any) -> tuple[int, int]:
        return RATE, 2

    def open(self, device: Any, rate: int, channels: int, latency: float | None = None) -> RtOutput:
        return RtOutput(self._rt, self.sd, 0, rate, channels, latency)


class _Tone:
    """An output Line's user playing 0.25 on every channel."""

    playing = True

    def pull(self, frames: int) -> np.ndarray:
        return np.full((2, frames), 0.25, dtype=np.float32)

    def late(self, frames: int) -> bool:
        return False


def test_an_output_line_on_the_c_callback_says_so_and_plays_its_users(rt):
    backend = _OutputBackend(rt)
    line = OutputLine(("output", None), backend, lambda: 0.0, latency=0.02)
    line.open()
    tone = _Tone()
    line.add_user(tone)
    try:
        assert line.c_callback
        speaker = Speaker(rt, backend.sd.opened[0], 2)
        assert wait_until(lambda: line._stream is not None and line._stream.write_available < 256)
        assert wait_until(lambda: np.all(speaker.period() == 0.25)), "the Line fed the ring the device plays"
        assert line.late_writes == 0
    finally:
        line.remove_user(tone)
        line.close()


class _LateTone(_Tone):
    """A user whose audio is always a little late, as a File Player paced in Python is."""

    def late(self, frames: int) -> bool:
        return True


def test_an_empty_ring_is_fed_though_the_device_reports_a_long_latency(rt):
    """The built-in speakers report ~20 ms of their own: the Line must not count it as audio held.

    Counted, the Line waited for late audio while the ring was empty, and the device ran dry
    (the live check of #323 slice 3: 70 late a minute on the speakers, none on BlackHole).
    """
    backend = _OutputBackend(rt, device_latency=0.02)
    line = OutputLine(("output", None), backend, lambda: 0.0, latency=0.02)
    line.open()
    tone = _LateTone()
    line.add_user(tone)
    try:
        speaker = Speaker(rt, backend.sd.opened[0], 2)
        assert wait_until(lambda: np.all(speaker.period() == 0.25)), "the Line fed the empty ring"
    finally:
        line.remove_user(tone)
        line.close()


def test_an_output_that_does_not_open_is_refused_and_frees_its_ring(rt, monkeypatch):
    from haybale_audio.io import portaudio_system
    from haybale_audio.io.portaudio_system import PortAudioOutputBackend
    from haywire.api import Refusal

    class PortAudioError(Exception):
        pass

    sd = FakeSounddevice(rt)
    sd.PortAudioError = PortAudioError  # type: ignore[attr-defined]

    def refuse(**kwargs: Any) -> FakePortAudioStream:
        raise PortAudioError("Invalid number of channels", -9998)

    monkeypatch.setattr(sd, "_StreamBase", refuse)
    freed: list[Any] = []
    monkeypatch.setattr(RtOutput, "_free", lambda self: freed.append(self))
    monkeypatch.setitem(sys.modules, "sounddevice", sd)
    monkeypatch.setattr(portaudio_system, "_index", lambda device, kind: 0)
    monkeypatch.setattr(portaudio_system, "_extra_settings", lambda sd, index, kind: None)
    with pytest.raises(Refusal, match="does not have this many channels"):
        PortAudioOutputBackend().open("Speakers", RATE, 64, 0.02)
    assert len(freed) == 1, "the ring goes with the stream"
