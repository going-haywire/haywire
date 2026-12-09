"""Monitoring a device: the Lines' peak meters, the meters' frames, the row bar, listening and the
test tone; on fake sound systems.
"""

from __future__ import annotations

import asyncio
import math
import struct
import tracemalloc
from collections.abc import MutableMapping
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from haybale_audio.editors.meter_stream import MeterStream, encode_frame
from haybale_audio.io.device import DEFAULT_DEVICE
from haybale_audio.io.lines import Lines
from haybale_audio.io.meter import CLIP_BYTE, FULL_BYTE, PeakMeter, level_byte
from haybale_audio.io.monitor_users import TONE_DB, TONE_S, Listening, ToneUser, tone_frames
from haybale_audio.manager.device_list import AudioDevice
from haybale_audio.manager.monitor import (
    HOLD_S,
    RowLevel,
    SideNumbers,
    SideTap,
    SideTrouble,
    row_step,
    side_numbers,
)
from haybale_audio.states.devices_state import AudioDevicesState
from haybale_audio.value import AudioBlock
from haywire.api import Refusal
from tests.audio.test_audio_devices_state import BUILT_IN, HEADSET
from tests.audio.test_device_in import FakeInputBackend
from tests.audio.test_device_out import FakeBackend, FakeStream, Speaker
from tests.audio.test_lines import _Plugged

pytestmark = pytest.mark.unit

TONE_PEAK = 10 ** (TONE_DB / 20)


@pytest.fixture
def system() -> _Plugged:
    return _Plugged(BUILT_IN, HEADSET)


@pytest.fixture
def state(tmp_path: Path, system: _Plugged, monkeypatch: pytest.MonkeyPatch):
    """A state without its watch thread; Lines close at once."""
    state = AudioDevicesState()
    state.system = lambda: system
    state.watch_s = lambda: 60.0
    state.grace_s = lambda: 0.0
    state.list_path = lambda: tmp_path / "audio-devices.toml"
    monkeypatch.setattr(state, "_start_watch", lambda: None)
    state.save_device(AudioDevice("Headset", input=HEADSET, output=HEADSET))
    yield state
    state.on_disable()


# -- PeakMeter --------------------------------------------------------------------------------


def test_a_meter_without_a_tap_does_nothing():
    meter = PeakMeter(2)
    meter.note(np.ones((2, 64), dtype=np.float32))
    assert not meter.tapped
    tap = meter.open_tap()
    assert meter.tapped
    assert not tap.take().any(), "a block noted before the tap opened is not in it"


def test_each_tap_takes_each_channels_absolute_peak_since_its_last_take():
    meter = PeakMeter(2)
    first, second = meter.open_tap(), meter.open_tap()
    block = np.zeros((2, 64), dtype=np.float32)
    block[0, 3], block[1, 9] = 0.25, -0.5
    meter.note(block)
    assert np.allclose(first.take(), [0.25, 0.5]), "a negative peak counts by its size"
    meter.note(block * 0.5)
    assert np.allclose(first.take(), [0.125, 0.25]), "taking starts the count again"
    assert np.allclose(second.take(), [0.25, 0.5]), "each tap counts for itself"
    meter.close_tap(first)
    meter.note(block)
    assert not first.take().any(), "a closed tap gets nothing"


def test_a_block_of_another_channel_count_is_ignored():
    meter = PeakMeter(2)
    tap = meter.open_tap()
    meter.note(np.ones((1, 64), dtype=np.float32))
    assert not tap.take().any()


def test_noting_a_block_allocates_no_array():
    """Counted in ``meter.py`` only.

    tracemalloc files numpy's allocations under the line calling it, and other threads of the test
    process (other tests' streams) allocate meanwhile.
    """
    import haybale_audio.io.meter as meter_module

    meter = PeakMeter(8)
    meter.open_tap()
    meter.open_tap()
    block = np.random.default_rng(1).standard_normal((8, 256)).astype(np.float32)
    meter.note(block)  # warm up
    only_meter = [tracemalloc.Filter(True, meter_module.__file__)]
    tracemalloc.start()
    try:
        before = tracemalloc.take_snapshot().filter_traces(only_meter)
        for _ in range(200):
            meter.note(block)
        after = tracemalloc.take_snapshot().filter_traces(only_meter)
    finally:
        tracemalloc.stop()
    grown = sum(stat.size_diff for stat in after.compare_to(before, "filename") if stat.size_diff > 0)
    assert grown < 2048, f"{grown} bytes kept over 200 blocks"


def test_a_level_byte_runs_from_the_floor_to_full_scale_and_marks_a_clip():
    assert level_byte(0.0) == 0
    assert level_byte(10 ** (-61 / 20)) == 0, "below -60 dBFS"
    assert level_byte(10 ** (-30 / 20)) == round(FULL_BYTE / 2)
    assert level_byte(0.99) == FULL_BYTE
    assert level_byte(1.0) == CLIP_BYTE
    assert level_byte(2.0) == CLIP_BYTE
    assert level_byte(math.inf) == CLIP_BYTE


def test_a_peak_that_is_not_a_number_reads_as_a_clip():
    """A graph's broken signal (an unstable filter) shows on the clip mark; it never raises."""
    assert level_byte(math.nan) == CLIP_BYTE
    meter = PeakMeter(2)
    tap = meter.open_tap()
    block = np.zeros((2, 64), dtype=np.float32)
    block[1, 5] = np.nan
    meter.note(block)
    assert encode_frame([(3, tap.take())])[2:] == bytes((3, 2, 0, CLIP_BYTE))


# -- the Lines' meters ------------------------------------------------------------------------


def test_an_input_line_meters_each_block_it_hands_its_users():
    backend = FakeInputBackend(channels=2)
    lines = Lines(lambda: FakeBackend(), lambda: backend)
    line = lines.take_input(None, Listening())
    tap = line.meter.open_tap()
    assert backend.stream is not None
    backend.stream.feed(-0.5)
    assert np.allclose(tap.take(), [0.5, 0.5])
    line.close()


def test_an_output_line_meters_what_its_users_play():
    from haybale_audio.io.device import DeviceOutput

    lines = Lines(lambda: FakeBackend(channels=2), lambda: FakeInputBackend())
    tone = ToneUser()
    line = lines.take_output(None, tone)
    tap = line.meter.open_tap()
    tone.play(line)
    stream = line._stream
    assert isinstance(stream, FakeStream)
    for _ in range(40):
        stream.period(256)
    tone.look()
    assert np.allclose(tap.take(), TONE_PEAK, atol=0.002), "the tone on both channels, as it played"
    out = DeviceOutput(lines=lines, resolve=lambda: None)
    out.write(AudioBlock(np.full((2, 256), -0.5, dtype=np.float32), 48000))
    assert np.allclose(tap.take(), [0.5, 0.5], atol=0.001), "a Device Out notes what it writes (faded in)"
    out.close()
    line.remove_user(tone)


# -- the meters' frames -----------------------------------------------------------------------


def test_a_frame_carries_each_slots_channels_after_its_length():
    frame = encode_frame([(1, np.array([0.0, 1.0])), (7, np.array([10 ** (-30 / 20)]))])
    (length,) = struct.unpack("<H", frame[:2])
    assert length == len(frame) - 2
    assert frame[2:] == bytes((1, 2, 0, CLIP_BYTE, 7, 1, round(FULL_BYTE / 2)))
    assert encode_frame([]) == b"\x00\x00", "an empty frame still says the meters fall"


def test_the_stream_sends_the_sides_that_run_and_skips_a_failing_one():
    stream = MeterStream("/test-meters", register=False)
    quiet = stream.add(lambda: None)
    loud = stream.add(lambda: np.array([1.0]))

    def broken() -> np.ndarray:
        raise RuntimeError("gone")

    stream.add(broken)
    stream.add(lambda: np.array([math.nan, 0.0]))
    assert stream.frame()[2:] == bytes((loud, 1, CLIP_BYTE, 4, 2, CLIP_BYTE, 0))
    stream.remove(loud)
    stream.remove(4)
    assert quiet in stream.slots
    assert loud not in stream.slots
    assert stream.frame() == b"\x00\x00"


@pytest.mark.anyio
async def test_the_route_streams_unencoded_frames_past_the_gzip_middleware():
    """``.insights/project_gzip_holds_streamed_frames.md``: gzip would hold every frame back.

    Through the app wrapped as ``ui.run`` wraps it, by a client that accepts gzip, as a browser.
    """
    from fastapi.middleware.gzip import GZipMiddleware
    from nicegui import app

    stream = MeterStream()
    sent: list[MutableMapping[str, Any]] = []
    enough = asyncio.Event()
    asked = False

    async def receive() -> dict[str, Any]:
        nonlocal asked
        if not asked:
            asked = True
            return {"type": "http.request", "body": b"", "more_body": False}
        await enough.wait()
        return {"type": "http.disconnect"}

    async def send(message: MutableMapping[str, Any]) -> None:
        sent.append(message)
        if sum(1 for m in sent if m["type"] == "http.response.body") >= 3:
            enough.set()

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": stream.endpoint,
        "raw_path": stream.endpoint.encode(),
        "root_path": "",
        "query_string": b"",
        "headers": [(b"accept-encoding", b"gzip"), (b"host", b"test")],
        "client": ("127.0.0.1", 1),
        "server": ("test", 80),
    }
    try:
        await asyncio.wait_for(GZipMiddleware(app)(scope, receive, send), timeout=10)
    finally:
        stream.cleanup()
    start = sent[0]
    assert start["type"] == "http.response.start"
    assert start["status"] == 200
    headers = dict(start["headers"])
    assert headers[b"content-encoding"] == b"identity", "not gzip"
    assert headers[b"content-type"] == b"application/octet-stream"
    bodies = [m["body"] for m in sent if m["type"] == "http.response.body"]
    assert bodies[:3] == [b"\x00\x00"] * 3, "each frame as it is made, none held back"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def test_the_route_is_added_and_removed_by_cleanup():
    from nicegui import app

    stream = MeterStream()
    assert any(getattr(r, "path", None) == stream.endpoint for r in app.routes)
    stream.cleanup()
    assert not any(getattr(r, "path", None) == stream.endpoint for r in app.routes)


# -- the row bar ------------------------------------------------------------------------------


def test_the_row_bar_holds_the_loudest_level_and_turns_amber_after_a_clip_or_a_dropout():
    now = [0.0]
    level = RowLevel(clock=lambda: now[0])
    line = object()
    assert level.update(None, {}) == (0, False)
    assert level.update(np.array([0.01, 0.5]), {line: 0}) == (row_step(-6.0), False)
    now[0] = 1.0
    assert level.update(np.array([0.0, 0.0]), {line: 0})[0] == 3, "held through a pause"
    now[0] = HOLD_S + 0.5
    assert level.update(np.array([0.0, 0.0]), {line: 0}) == (0, False), "the hold ends"
    assert level.update(np.array([1.0]), {line: 0})[1], "a clip"
    now[0] += HOLD_S
    assert not level.update(None, {line: 0})[1]
    assert level.update(None, {line: 1})[1], "a new dropout"


def test_a_side_that_resumes_with_old_dropouts_is_no_new_trouble():
    """Counts are compared per Line: an output pausing and resuming adds its old count back."""
    now = [0.0]
    level = RowLevel(clock=lambda: now[0])
    mic, speaker = object(), object()
    assert not level.update(None, {mic: 0, speaker: 7})[1], "the first look is the baseline"
    now[0] = 1.0
    assert not level.update(None, {mic: 0})[1], "the output paused"
    now[0] = 2.0
    assert not level.update(None, {mic: 0, speaker: 7})[1], "resumed, no new dropout"
    assert not level.update(None, {mic: 0, object(): 3})[1], "a new Line's count is its baseline"


def _side(dropouts: int, missed_ms: float = 0.0) -> SideNumbers:
    return SideNumbers(48000, 256, 5.0, dropouts, 2, missed_ms)


def test_a_side_is_in_trouble_for_the_hold_time_after_its_counts_grow():
    """What Diagnostics' Warnings shows the fold-out's numbers for, as long as a node shows Dropouts."""
    now = [0.0]
    trouble = SideTrouble(hold_s=10.0, clock=lambda: now[0])
    assert not trouble.look("out", _side(3)), "counts from before the first look are no news"
    now[0] = 1.0
    assert trouble.look("out", _side(4))
    now[0] = 10.9
    assert trouble.look("out", _side(4)), "within the hold time"
    now[0] = 11.0
    assert not trouble.look("out", _side(4))
    assert trouble.look("out", _side(4, missed_ms=20.0)), "missed input counts too"


def test_a_side_whose_counts_start_again_is_not_in_trouble():
    """The Line opened again (a replug, a revive): its counts restart from 0."""
    trouble = SideTrouble(clock=lambda: 0.0)
    trouble.look("in", _side(5))
    assert not trouble.look("in", _side(0))


def test_a_peak_that_is_not_a_number_turns_the_row_bar_amber_at_full_scale():
    level = RowLevel(clock=lambda: 0.0)
    assert level.update(np.array([0.0, np.nan]), {}) == (3, True)


def test_row_steps():
    assert [row_step(db) for db in (-math.inf, -61.0, -45.0, -20.0, -3.0)] == [0, 0, 1, 2, 3]


# -- listening and the test tone --------------------------------------------------------------


def test_listening_opens_an_input_no_graph_uses_and_a_tap_follows_it(state, system):
    tap = SideTap(state, "Headset", "input")
    assert tap.take() is None, "not open"
    assert state.health("Headset", "input").state == "closed"
    user = Listening()
    line = state.listen("Headset", user)
    assert state.health("Headset", "input").state != "closed", "in use while listening"
    assert tap.take() is None, "the first look starts the count"
    assert system.in_backend.stream is not None
    system.in_backend.stream.feed(0.25)
    peaks = tap.take()
    assert peaks is not None
    assert np.allclose(peaks, 0.25)
    numbers = side_numbers(line)
    assert (numbers.sample_rate, numbers.channels, numbers.period_frames) == (48000, 2, 256)
    assert "48 kHz · 2 ch · period 256" in numbers.text()
    assert numbers.text().endswith("0 dropouts"), "nothing missed, nothing said"
    system.in_backend.stream.feed(missed=4800)
    system.in_backend.stream.feed(overflowed=True)
    numbers = side_numbers(line)
    assert (numbers.dropouts, numbers.missed_ms) == (2, 100.0), "a gap is a dropout too"
    assert numbers.text().endswith("· 2 dropouts · missed 100 ms")
    line.remove_user(user)
    assert line.closed, "no grace period here: the last user closes it"
    assert tap.take() is None
    tap.close()


def test_listening_to_a_device_not_plugged_in_is_refused(state, system):
    system.devices.remove(HEADSET)
    state.refresh()
    with pytest.raises(Refusal):
        state.listen("Headset", Listening())


def test_the_test_tone_plays_once_on_every_channel_and_leaves_the_line(state, system):
    tone = ToneUser()
    with Speaker(system.out_backend) as speaker:
        state.play_test_tone("Headset", tone)
    played = np.concatenate(speaker.played)
    assert played.shape[1] == 2
    loud = np.abs(played).max(axis=0)
    assert np.allclose(loud, TONE_PEAK, atol=0.002), "quiet, on both channels"
    sounding = np.flatnonzero(np.abs(played).max(axis=1) > 1e-4)
    assert abs((sounding[-1] - sounding[0]) / 48000 - TONE_S) < 0.01, "a second"
    assert abs(played[sounding[0], 0]) < 0.001, "it fades in"
    assert state.line_of("Headset", "output") is None, "it left the Line, which closed"


def test_the_test_tone_sums_with_what_else_plays(state, system):
    from haybale_audio.io.device import DeviceOutput

    def resolve() -> str:
        return state.resolve("Headset", "output")

    out = DeviceOutput(lines=state.lines, resolve=resolve)
    out.write(AudioBlock(np.zeros((1, 256), dtype=np.float32), 48000))
    try:
        tone = ToneUser()
        state.play_test_tone("Headset", tone)
        assert out.line is not None
        assert not out.line.closed, "the node's Line stays"
        assert out.line is state.line_of("Headset", "output"), "one Line for both"
    finally:
        out.close()


def test_the_tone_fades_in_and_out_on_every_channel():
    tone = tone_frames(1000, 3)
    assert tone.shape == (round(TONE_S * 1000), 3)
    assert (tone[:, 0] == tone[:, 2]).all()
    assert abs(tone[0, 0]) < 1e-6
    assert abs(tone[-1, 0]) < 1e-6
    assert not ToneUser().done, "nothing played before its Line"


def test_system_default_can_be_listened_to(state, system):
    user = Listening()
    line = state.listen(DEFAULT_DEVICE, user)
    assert line is state.line_of(DEFAULT_DEVICE, "input")
    line.remove_user(user)
