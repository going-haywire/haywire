"""PullBuffer, mix and the Audio Mixer node: per-input ports, buffering and summing."""

from __future__ import annotations

import importlib
import logging
import re
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import numpy as np
import pytest

from haybale_audio.dsp.buffer import CATCH_UP_SECONDS, PullBuffer
from haybale_audio.dsp.mix import mix
from haybale_audio.value import AudioBlock
from tests.conftest import make_edge, make_node


def _block(value: float, channels: int = 1, frames: int = 256, rate: int = 48000) -> AudioBlock:
    return AudioBlock(np.full((channels, frames), value, dtype=np.float32), rate)


@pytest.mark.unit
def test_buffer_is_silent_until_prefilled_and_restarts_after_a_stall():
    buf = PullBuffer(48000, 1, 256, prefill_blocks=2)
    buf.write(_block(0.5))
    assert buf.read(256) is None, "236 frames after the converter's first block is short of 512"
    buf.write(_block(0.5))
    buf.write(_block(0.5))
    out = buf.read(256)
    assert out is not None
    assert out.shape == (1, 256)
    assert buf.read(1000) is not None, "asking for more than is queued pads with silence"
    assert buf.restarts == 1
    assert buf.read(256) is None, "playback waits for the prefill again"


@pytest.mark.unit
def test_buffer_starts_playing_at_its_prefill_depth():
    buf = PullBuffer(48000, 1, 256, prefill_blocks=2)
    for _ in range(40):
        buf.write(_block(0.5))  # written long before the first read
    assert buf.depth > 5000
    assert buf.read(256) is not None
    assert buf.depth == 2 * 256 - 256, "the excess is dropped and the first read is taken from the rest"


@pytest.mark.unit
def test_a_burst_while_playing_is_kept():
    """A producer that catches up after a hold: the burst plays late, nothing is dropped (#429)."""
    buf = PullBuffer(48000, 1, 256, prefill_blocks=2)
    for _ in range(3):
        buf.write(_block(0.25))
    buf.read(256)
    for _ in range(20):
        buf.write(_block(0.25))
    assert buf.overruns == 0
    assert buf.depth > 4000


@pytest.mark.unit
def test_buffer_converts_rate_and_channels():
    buf = PullBuffer(48000, 2, 256, prefill_blocks=1)
    for _ in range(10):
        buf.write(_block(0.25, channels=1, frames=441, rate=44100))
    out = buf.read(256)
    assert out is not None
    assert out.shape == (2, 256)
    assert np.allclose(out[0], out[1])


@pytest.mark.unit
def test_mix_sums_with_gains_and_fits_channels():
    mono = np.full((1, 4), 0.5, dtype=np.float32)
    stereo = np.array([[0.1] * 4, [0.3] * 4], dtype=np.float32)
    out = mix([(mono, 1.0), (stereo, 2.0)], channels=2, frames=4)
    np.testing.assert_allclose(out[0], 0.7)
    np.testing.assert_allclose(out[1], 1.1)
    assert out.dtype == np.float32


@pytest.mark.unit
def test_mix_of_nothing_is_silence():
    assert not mix([], 2, 8).any()


def _mixer(graph: Any):
    mod = importlib.import_module("haybale_audio.nodes.audio_mixer")
    wrapper = make_node(graph, mod.AudioMixerNode.class_identity.registry_key, position=(0, 0))
    assert isinstance(wrapper.node, mod.AudioMixerNode), "an unknown key yields an ErrorNode"
    return wrapper


def _event(graph: Any):
    mod = importlib.import_module("haybale_audio.nodes.audio_event")
    return make_node(graph, mod.AudioEventNode.class_identity.registry_key, position=(0, 0))


def _pin(name: str, block: AudioBlock | None = None) -> MagicMock:
    ctx = MagicMock()
    ctx.control_pin = name
    ctx.trigger.payload = {"audio": block} if block is not None else {}
    return ctx


def _sources(graph: Any, mixer: Any, count: int) -> list[Any]:
    """Connect *count* Audio Events to the mixer's inputs; return their nodes."""
    events = []
    for n in range(count):
        event = _event(graph)
        make_edge(graph, event.node_id, "audio", mixer.node_id, f"in_{n}")
        events.append(event.node)
    graph.force_validation()
    return events


@pytest.mark.integration
def test_each_connected_source_gets_its_own_pins(graph_with_library_system):
    g = graph_with_library_system
    mixer = _mixer(g)
    assert "in_1" not in mixer.node.ports
    for n in range(2):
        make_edge(g, _event(g).node_id, "audio", mixer.node_id, f"in_{n}")
        for pin in (f"in_{n}", f"gain_{n}", f"mute_{n}"):
            assert pin in mixer.node.ports, pin
        assert f"write_{n}" not in mixer.node.ports, "an input collects its blocks without a Write pin"
        assert mixer.node.ports[f"in_{n}"].queues_values
        assert f"in_{n + 1}" in mixer.node.ports, "a fresh open input appears below"


@pytest.mark.integration
def test_removing_an_input_removes_its_gain_and_mute_and_undo_restores_them(graph_with_library_system):
    from haywire.core.graph.editor import Editor

    g = graph_with_library_system
    mixer = _mixer(g)
    _sources(g, mixer, 2)
    node = mixer.node
    assert node.ports["gain_0"].owner == "in_0"
    assert not node.ports["gain_0"].is_user_removable()
    node.ports["gain_0"].set_value(0.25)
    editor = Editor(g, mixer._node_factory)

    assert editor.remove_port(mixer.node_id, "in_0")
    assert not {"in_0", "gain_0", "mute_0"} & set(node.ports)
    assert {"in_1", "gain_1", "mute_1"} <= set(node.ports)

    assert editor.undo()
    g.force_validation()
    assert {"in_0", "gain_0", "mute_0"} <= set(node.ports)
    assert node.value("gain_0") == 0.25
    assert node.ports["in_0"].is_linked()


@pytest.mark.integration
def test_tick_mixes_the_inputs_with_gain_and_mute(graph_with_library_system):
    g = graph_with_library_system
    mixer = _mixer(g)
    events = _sources(g, mixer, 3)
    mixer.node.ports["gain_1"].set_value(0.5)
    mixer.node.ports["mute_2"].set_value(True)
    clock = _block(0.0)

    for _ in range(10):
        for event, value in zip(events, (0.25, 0.5, 0.9), strict=True):
            event.out("audio", _block(value))
    assert mixer.node.worker(_pin("tick", clock)) == "next"
    assert mixer.node.worker(_pin("tick", clock)) == "next"

    mixed = mixer.node.ports["mixed"].get_value()
    assert (mixed.channels, mixed.frames, mixed.sample_rate) == (1, 256, 48000)
    np.testing.assert_allclose(mixed.data, 0.5, atol=1e-3)


@pytest.mark.integration
def test_a_tick_takes_every_block_collected_since_the_last(graph_with_library_system):
    g = graph_with_library_system
    mixer = _mixer(g)
    (event,) = _sources(g, mixer, 1)
    for _ in range(10):
        event.out("audio", _block(0.4))

    mixer.node.worker(_pin("tick", _block(0.0)))

    assert mixer.node.drain("in_0") == []
    assert mixer.node.hb_buffers[0].depth > 0


@pytest.mark.integration
def test_blocks_written_before_the_first_tick_are_kept(graph_with_library_system):
    g = graph_with_library_system
    mixer = _mixer(g)
    (event,) = _sources(g, mixer, 1)
    for _ in range(10):
        event.out("audio", _block(0.4))
    clock = _block(0.0)
    mixer.node.worker(_pin("tick", clock))
    mixer.node.worker(_pin("tick", clock))
    np.testing.assert_allclose(mixer.node.ports["mixed"].get_value().data, 0.4, atol=1e-3)


@pytest.mark.integration
def test_input_that_has_not_filled_its_prefill_is_silent(graph_with_library_system):
    g = graph_with_library_system
    mixer = _mixer(g)
    (event,) = _sources(g, mixer, 1)
    event.out("audio", _block(0.4))
    mixer.node.worker(_pin("tick", _block(0.0)))
    assert not mixer.node.ports["mixed"].get_value().data.any()


@pytest.mark.integration
def test_blocks_beyond_an_inputs_limit_are_dropped_counted_and_logged(graph_with_library_system, caplog):
    g = graph_with_library_system
    mixer = _mixer(g)
    (event,) = _sources(g, mixer, 1)
    for _ in range(198):
        event.out("audio", _block(0.4))

    with caplog.at_level(logging.WARNING, logger="haybale_audio.nodes.audio_mixer"):
        mixer.node.worker(_pin("tick", _block(0.0)))

    assert mixer.node.hb_dropped == 6
    assert caplog.records, "no loss is silent: the status is one word, so the log says it"


@pytest.mark.integration
def test_a_reset_discards_the_collected_blocks(graph_with_library_system):
    g = graph_with_library_system
    mixer = _mixer(g)
    (event,) = _sources(g, mixer, 1)
    for _ in range(10):
        event.out("audio", _block(0.4))

    mixer.node.hb_reset()

    assert mixer.node.drain("in_0") == []


@pytest.mark.integration
def test_tick_without_a_triggering_audio_block_is_an_error(graph_with_library_system):
    mixer = _mixer(graph_with_library_system)
    # CS-V6: the message carries no fact to match.
    with pytest.raises(ValueError):  # noqa: PT011
        mixer.node.worker(_pin("tick"))


@pytest.mark.integration
def test_tick_mixes_inputs_of_other_rates_and_channels(graph_with_library_system):
    g = graph_with_library_system
    mixer = _mixer(g)
    clip, music = _sources(g, mixer, 2)
    clock = _block(0.0)

    for _ in range(20):
        clip.out("audio", _block(0.25, channels=1, frames=128, rate=24000))
        music.out("audio", _block(0.5, channels=2))
        mixer.node.worker(_pin("tick", clock))

    mixed = mixer.node.ports["mixed"].get_value()
    assert (mixed.channels, mixed.frames, mixed.sample_rate) == (2, 256, 48000)
    np.testing.assert_allclose(mixed.data, 0.75, atol=1e-2)


def _sine(start: int, frames: int, rate: int = 48000) -> AudioBlock:
    n = np.arange(start, start + frames)
    return AudioBlock(np.sin(2 * np.pi * 1000 * n / rate).astype(np.float32)[None, :] * 0.5, rate)


def _steps(signal: np.ndarray) -> float:
    """The largest jump between neighbouring frames."""
    return float(np.abs(np.diff(signal)).max())


@pytest.mark.unit
def test_buffer_fades_in_where_playback_starts():
    from haybale_audio.dsp.buffer import FADE_SECONDS

    buf = PullBuffer(48000, 1, 256, prefill_blocks=4)
    for i in range(12):  # more than the prefill: playback starts mid-waveform
        buf.write(_sine(i * 256, 256))
    out = buf.read(1024)
    assert out is not None
    fade = round(48000 * FADE_SECONDS)
    assert abs(out[0, 0]) < 0.01, "the first frame is near silence"
    assert _steps(out[0]) < 0.1, "no step anywhere: a 1 kHz sine at 0.5 moves at most 0.066 a frame"
    assert np.abs(out[0, fade:]).max() > 0.45, "full level after the fade"


@pytest.mark.unit
def test_buffer_ramps_to_silence_where_the_queue_runs_dry():
    from haybale_audio.dsp.buffer import FADE_SECONDS

    fade = round(48000 * FADE_SECONDS)
    buf = PullBuffer(48000, 1, 256, prefill_blocks=4)
    for i in range(6):
        buf.write(_sine(i * 256, 256))
    played = [buf.read(256) for _ in range(5)]
    assert all(p is not None for p in played)
    assert buf.restarts == 1, "the queue ran dry in the last read"
    rest = [buf.read(64) for _ in range(fade // 64 + 2)]
    assert rest[-1] is None, "after the ramp, reads wait for the prefill again"
    tail = [r for r in rest if r is not None]
    signal = np.concatenate([p for p in played if p is not None] + tail, axis=1)[0]
    assert _steps(signal) < 0.1, "the cut ramps down instead of stepping to silence"
    assert abs(signal[-1]) < 0.01


@pytest.mark.unit
def test_buffer_restarting_during_a_ramp_keeps_both_edges_smooth():
    buf = PullBuffer(48000, 1, 64, prefill_blocks=2)
    pieces = []
    for i in range(4):
        buf.write(_sine(i * 64, 64))
    for _ in range(4):
        pieces.append(buf.read(64))
    for i in range(4):  # the source comes back while the ramp still runs
        buf.write(_sine(1000 + i * 64, 64))
    for _ in range(6):
        pieces.append(buf.read(64))
    silence = np.zeros((1, 64), np.float32)
    signal = np.concatenate([p if p is not None else silence for p in pieces], axis=1)[0]
    assert _steps(signal) < 0.1


# An input's buffer follows the load (#452): in simulated time, a block of 256 frames at 48 kHz a tick.
RATE, BLOCK, PREFILL = 48000, 256, 8
STEP = BLOCK / RATE


def _input(growth: float = 0.5, drain_speed: float = 0.005, drain_delay: float = 30.0) -> PullBuffer:
    """An input as the mixer makes it: its prefill, and Audio settings' growth and drain (defaults)."""
    return PullBuffer(
        RATE, 1, BLOCK, PREFILL, growth=growth, drain_speed=drain_speed, drain_delay=drain_delay
    )


def _play(buf: PullBuffer, seconds: float) -> None:
    """The source delivers a block and the clock ticks, at their pace."""
    for _ in range(round(seconds / STEP)):
        buf.write(_block(0.5))
        buf.read(BLOCK)


def _wait(buf: PullBuffer, seconds: float) -> None:
    """Haywire held both for ``seconds``; the clock's catch-up then reaches the input before the source's."""
    owed = round(seconds / STEP)
    buf.note_wait(seconds)
    for _ in range(owed):  # the clock's catch-up, back to back
        buf.read(BLOCK)
    for _ in range(owed):  # then the source's
        buf.write(_block(0.5))


def _ms(frames: int) -> float:
    return frames * 1000 / RATE


@pytest.mark.unit
def test_an_input_dry_after_a_wait_keeps_its_sources_catch_up_so_a_wait_as_long_plays_clean():
    buf = _input()
    _play(buf, 2.0)
    _wait(buf, 0.088)
    _play(buf, 2.0)
    assert buf.restarts == 1, "a wait longer than the prefill runs it dry once"
    assert buf.grown

    _wait(buf, 0.088)
    _play(buf, 1.0)

    assert buf.restarts == 1, "it grew by the wait: a wait as long plays clean"


@pytest.mark.unit
def test_a_dry_is_put_down_to_the_longest_wait_whose_catch_up_still_runs():
    """Under load the clock's catch-up is not back to back: a gap in it is a wait too (#452 live check)."""
    buf = _input()
    _play(buf, 2.0)
    held = buf.depth
    owed = round(0.088 / STEP)
    buf.note_wait(0.088)
    for _ in range(6):
        buf.read(BLOCK)
    buf.note_wait(0.012)  # a gap in the catch-up, just before the input runs dry
    for _ in range(owed - 6):
        buf.read(BLOCK)
    for _ in range(owed):
        buf.write(_block(0.5))
    _play(buf, 1.0)

    refill = buf.last_refill
    assert refill is not None
    assert (refill.wait, refill.held) == (round(0.088 * RATE), held), (
        "the wait that ran it dry, and what it held then"
    )
    assert buf.grown


@pytest.mark.unit
def test_with_no_growth_an_input_runs_dry_at_every_wait_longer_than_its_prefill():
    buf = _input(growth=0.0)
    for _ in range(2):
        _play(buf, 2.0)
        _wait(buf, 0.088)
    _play(buf, 1.0)

    assert buf.restarts == 2
    assert buf.depth <= buf.target


@pytest.mark.unit
def test_an_input_grows_by_its_growth_at_most():
    buf = _input(growth=0.05)
    _play(buf, 2.0)
    _wait(buf, 0.213)
    _play(buf, 1.0)

    assert buf.grown
    assert buf.depth <= buf.ceiling, "the catch-up beyond the growth is not kept"


@pytest.mark.unit
def test_an_input_whose_source_stopped_plays_again_at_its_prefill():
    buf = _input()
    _play(buf, 2.0)
    for _ in range(40):  # the source stopped: the clock ticks on, nothing comes
        buf.read(BLOCK)
    for _ in range(40):  # it comes back with what it held
        buf.write(_block(0.5))
    _play(buf, 0.1)

    assert buf.restarts == 1
    assert not buf.grown, "no wait for a tick made it run dry, so no wait as long needs a larger buffer"
    assert buf.depth <= buf.target


@pytest.mark.unit
def test_a_grown_input_holds_for_the_drain_delay_then_drains_back_to_its_prefill():
    buf = _input(drain_speed=0.02, drain_delay=2.0)
    _play(buf, 2.0)
    _wait(buf, 0.088)
    _play(buf, 0.5)
    grown = buf.depth
    _play(buf, 1.4)
    assert abs(buf.depth - grown) < BLOCK, "held while a wait as long may come again"

    _play(buf, 20.0)

    assert not buf.grown
    assert buf.depth <= buf.target + 2 * BLOCK
    assert buf.restarts == 1, "it drains by playing faster, not by a cut"


@pytest.mark.unit
def test_at_drain_speed_0_a_grown_input_is_cut_back_once_the_drain_delay_passed():
    buf = _input(drain_speed=0.0, drain_delay=1.0)
    _play(buf, 2.0)
    _wait(buf, 0.088)
    _play(buf, 0.8)
    assert buf.grown

    _play(buf, 0.5)

    assert not buf.grown
    assert buf.depth <= buf.target


@pytest.mark.unit
def test_after_a_skip_the_sources_catch_up_is_cut_to_what_the_input_held():
    """A clock more than 0.5 s behind skips what it owes; a Device In delivers it all, late (#452)."""
    buf = _input()
    _play(buf, 2.0)
    buf.note_wait(1.0)
    buf.read(BLOCK)  # the clock's one tick after the hold
    buf.skip()  # it ticks at its pace again: it skipped the rest
    for _ in range(round(1.0 / STEP)):  # the source's catch-up comes after
        buf.write(_block(0.5))
    _play(buf, CATCH_UP_SECONDS + 0.05)  # through the skip's window, as far as a refill would run

    assert buf.depth <= buf.target, "the hold is not kept as latency"
    assert _ms(buf.skipped) > 900
    assert buf.restarts == 0
    assert buf.last_refill is None, "an input cut back to what it held plays on: no refill (#491)"


def _left_behind(buf: PullBuffer, blocks: int) -> None:
    """A hold the clock skipped, after which the source's own skip left it ``blocks`` behind (#491)."""
    buf.note_wait(1.381)
    buf.read(BLOCK)  # the clock's one tick after the hold
    buf.write(_block(0.5))
    buf.skip()  # the clock ticks at its pace again: it skipped the rest
    for _ in range(blocks):  # the source skipped its backlog later, and further
        buf.read(BLOCK)


@pytest.mark.unit
def test_an_input_left_more_than_two_blocks_below_after_a_skip_refills_at_the_windows_end():
    """Left below, it ran dry at the next wait longer than it held, for ~35 s (#491)."""
    buf = _input()
    _play(buf, 2.0)
    steady = buf.depth
    _left_behind(buf, 3)

    _play(buf, CATCH_UP_SECONDS + 0.05)  # the window, and the refill's 3 blocks with a margin

    assert abs(buf.depth - steady) < BLOCK, "it holds its depth again"
    assert buf.refilled > 2 * BLOCK, "by playing silence for what it stood below"


@pytest.mark.unit
def test_an_input_within_two_blocks_below_after_a_skip_plays_on():
    """Two blocks are a consumer's jitter: a refill there would be a gap for nothing (#491)."""
    buf = _input()
    _play(buf, 2.0)
    _left_behind(buf, 2)

    _play(buf, CATCH_UP_SECONDS + 0.05)

    assert buf.last_refill is None, "it played every read"
    assert buf.refilled == 0


@pytest.fixture
def ticks(monkeypatch) -> list[float]:
    """The mixer's monotonic clock, moved on by the test."""
    now = [1000.0]
    clock = SimpleNamespace(monotonic=lambda: now[0])
    monkeypatch.setattr(importlib.import_module("haybale_audio.nodes.audio_mixer"), "time", clock)
    return now


def _ticker(mixer: Any, now: list[float]):
    clock = _block(0.0)

    def tick(after: float) -> None:
        now[0] += after
        mixer.node.worker(_pin("tick", clock))

    return tick


@pytest.mark.integration
def test_after_a_wait_the_tick_clock_skipped_each_input_skips_its_sources_catch_up(
    graph_with_library_system, ticks, caplog
):
    g = graph_with_library_system
    mixer = _mixer(g)
    (event,) = _sources(g, mixer, 1)
    tick = _ticker(mixer, ticks)
    for _ in range(200):
        event.out("audio", _block(0.4))
        tick(STEP)
    for _ in range(188):  # a Device In's catch-up of a hold of 1 s
        event.out("audio", _block(0.4))

    with caplog.at_level(logging.WARNING, logger="haybale_audio.nodes.audio_mixer"):
        tick(1.0)  # an Audio Clock's one tick after the hold
        for _ in range(400):  # then it ticks at its pace: it skipped the rest
            event.out("audio", _block(0.4))
            tick(STEP)

    buffer = mixer.node.hb_buffers[0]
    assert buffer.depth <= buffer.target, "the hold is not kept as latency"
    skips = [r for r in caplog.records if round(_ms(buffer.skipped)) in _numbers(r.getMessage())]
    assert skips, "what it skipped is logged"


@pytest.mark.integration
def test_an_inputs_refill_after_a_skip_is_logged_and_is_not_a_dropout(
    graph_with_library_system, ticks, caplog
):
    """The refill replaces a dropout at a later wait, so the status does not count it (#491)."""
    g = graph_with_library_system
    mixer = _mixer(g)
    (event,) = _sources(g, mixer, 1)
    tick = _ticker(mixer, ticks)
    for _ in range(200):
        event.out("audio", _block(0.4))
        tick(STEP)

    with caplog.at_level(logging.WARNING, logger="haybale_audio.nodes.audio_mixer"):
        event.out("audio", _block(0.4))
        tick(1.381)  # an Audio Clock's one tick after the hold
        for _ in range(4):  # it ticks at its pace again; the File Player skipped its backlog later
            tick(STEP)
        for _ in range(220):
            event.out("audio", _block(0.4))
            tick(STEP)

    buffer = mixer.node.hb_buffers[0]
    assert buffer.refilled > 2 * BLOCK
    assert buffer.restarts == 0
    lines = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert [line for line in lines if round(_ms(buffer.refilled)) in _numbers(line)], (
        "the refill's silence is logged"
    )


@pytest.mark.integration
def test_a_tick_clock_that_catches_up_back_to_back_skips_nothing(graph_with_library_system, ticks):
    """A Device In as the tick delivers what it owes after a hold, back to back: nothing is skipped."""
    g = graph_with_library_system
    mixer = _mixer(g)
    (event,) = _sources(g, mixer, 1)
    tick = _ticker(mixer, ticks)
    for _ in range(200):
        event.out("audio", _block(0.4))
        tick(STEP)
    for _ in range(188):
        event.out("audio", _block(0.4))

    tick(1.0)
    for _ in range(187):
        tick(0.0001)
    for _ in range(200):
        event.out("audio", _block(0.4))
        tick(STEP)

    buffer = mixer.node.hb_buffers[0]
    assert buffer.skipped == 0
    assert buffer.restarts == 0


@pytest.mark.integration
def test_a_wait_in_the_mixers_first_second_does_not_grow_its_inputs(graph_with_library_system, ticks):
    """The first block takes the device's Line, which can hold the mixer's flow for 300 ms at every start."""
    g = graph_with_library_system
    mixer = _mixer(g)
    (event,) = _sources(g, mixer, 1)
    tick = _ticker(mixer, ticks)
    for _ in range(20):
        event.out("audio", _block(0.4))
        tick(STEP)

    tick(0.3)  # the clock's ticks waited in its queue: they come back to back
    for _ in range(56):
        tick(0.0001)
    for _ in range(200):
        event.out("audio", _block(0.4))
        tick(STEP)

    buffer = mixer.node.hb_buffers[0]
    assert buffer.restarts == 1
    assert not buffer.grown, "no later wait repeats the start's own"


def _numbers(text: str) -> set[int]:
    return {int(n) for n in re.findall(r"\d+", text)}


@pytest.mark.integration
def test_an_inputs_dropout_after_a_wait_is_logged_with_the_wait_and_what_it_grew_to(
    graph_with_library_system, ticks, caplog
):
    g = graph_with_library_system
    mixer = _mixer(g)
    (event,) = _sources(g, mixer, 1)
    tick = _ticker(mixer, ticks)
    for _ in range(200):
        event.out("audio", _block(0.4))
        tick(STEP)

    with caplog.at_level(logging.WARNING, logger="haybale_audio.nodes.audio_mixer"):
        tick(0.088)  # the clock's catch-up first, back to back
        for _ in range(16):
            tick(0.0001)
        for _ in range(17):  # then the source's
            event.out("audio", _block(0.4))
        for _ in range(50):
            event.out("audio", _block(0.4))
            tick(STEP)

    buffer = mixer.node.hb_buffers[0]
    refill = buffer.last_refill
    assert refill is not None
    lines = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    named = [line for line in lines if {88, round(_ms(refill.kept))} <= _numbers(line)]
    assert named, "the dropout's line names the wait and what the input grew to"


@pytest.mark.integration
def test_the_status_is_one_word_and_says_dropouts_once_an_input_ran_dry_twice(
    graph_with_library_system, ticks
):
    from haybale_audio.manager.dropouts import DROPOUTS

    g = graph_with_library_system
    mixer = _mixer(g)
    (event,) = _sources(g, mixer, 1)
    tick = _ticker(mixer, ticks)
    for _ in range(200):
        event.out("audio", _block(0.4))
        tick(STEP)
    assert mixer.node.value("status") == "Playing"

    for _ in range(2):  # the source stops twice, each long enough to run its input dry
        for _ in range(20):
            tick(STEP)
        for _ in range(200):
            event.out("audio", _block(0.4))
            tick(STEP)

    assert mixer.node.value("status") == DROPOUTS
