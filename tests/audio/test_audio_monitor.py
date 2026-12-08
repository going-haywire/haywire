"""Monitoring a device: the Lines' peak meters, the meters' frames, the row bar, listening and the
test tone; on fake sound systems.
"""

from __future__ import annotations

import asyncio
import math
from collections.abc import MutableMapping
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from haybale_audio.editors.meter_stream import MeterStream, encode_frame
from haybale_audio.io.lines import Lines
from haybale_audio.io.meter import CLIP_BYTE, FULL_BYTE, PeakMeter, level_byte
from haybale_audio.io.monitor_users import TONE_DB, TONE_S, Listening, ToneUser
from haybale_audio.manager.device_list import AudioDevice
from haybale_audio.manager.monitor import HOLD_S, RowLevel, SideTap, row_step, side_numbers
from haybale_audio.states.devices_state import AudioDevicesState
from haybale_audio.value import AudioBlock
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
    out = DeviceOutput(prefill_blocks=1, lines=lines, resolve=lambda: None)
    out.write(AudioBlock(np.full((2, 256), -0.5, dtype=np.float32), 48000))
    assert np.allclose(tap.take(), [0.5, 0.5], atol=0.001), "a Device Out notes what it writes (faded in)"
    out.close()
    line.remove_user(tone)


# -- the meters' frames -----------------------------------------------------------------------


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
