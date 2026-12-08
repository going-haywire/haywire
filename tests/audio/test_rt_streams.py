"""The C callbacks (``rt_streams``): the loader, the input stream and its Line, and the output mixer.

Against a fake PortAudio.

The fake PortAudio opens nothing: the test calls haywire-audiocore's real callback where PortAudio's
thread would, with the buffers and times PortAudio would hand it. Where the package is missing (a
platform without its wheel), the tests of the C path skip.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from haybale_audio.io.lines import LINE_BLOCK
from haybale_audio.io.rt_streams import RtInput, RtLibrary, RtOutput, rt_library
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


# --- the Line on it ------------------------------------------------------------------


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
