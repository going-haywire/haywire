"""Audio Clock, File Player, Clip Player and Recorder nodes."""

from __future__ import annotations

import importlib
from typing import Any
from unittest.mock import MagicMock

import numpy as np
import pytest

from tests.conftest import make_node

pytestmark = pytest.mark.integration


def _node(graph: Any, module: str, name: str) -> Any:
    cls = getattr(importlib.import_module(f"haybale_audio.nodes.{module}"), name)
    wrapper = make_node(graph, cls.class_identity.registry_key, position=(0, 0))
    assert isinstance(wrapper.node, cls), "an unknown key yields an ErrorNode"
    return wrapper.node


def _context(pin: str) -> MagicMock:
    ctx = MagicMock()
    ctx.control_pin = pin
    return ctx


def _subscribers() -> dict:
    cb = importlib.import_module("haybale_audio.types.callback").AUDIO_CALLBACK
    return {"edge": cb(name="listener")}


def test_clock_without_subscriber_does_not_start(graph_with_library_system):
    node = _node(graph_with_library_system, "audio_clock", "AudioClockNode")
    assert node.worker(_context("start")) is None
    assert node.ports["status"].get_value() == "No subscriber"


def test_recorder_writes_blocks_and_closes_on_stop(graph_with_library_system, tmp_path, monkeypatch):
    mod = importlib.import_module("haybale_audio.nodes.recorder")
    target = tmp_path / "rec.wav"
    monkeypatch.setattr(mod, "resolve_volume_path", lambda path: target)
    node = _node(graph_with_library_system, "recorder", "RecorderNode")
    block = importlib.import_module("haybale_audio.value").AudioBlock.silence(2, 256, 48000)

    for _ in range(3):
        assert node.worker(_context("write"), audio=block, path="vol://rec.wav") == "next"
    assert node.ports["frames"].get_value() == 768
    assert node.worker(_context("stop")) is None

    import soundfile as sf

    data, rate = sf.read(str(target), dtype="float32")
    assert (data.shape, rate) == ((768, 2), 48000)


def _clip(value: float, frames: int, channels: int = 1, rate: int = 48000) -> Any:
    block_cls = importlib.import_module("haybale_audio.value").AudioBlock
    return block_cls(np.full((channels, frames), value, np.float32), rate)


@pytest.mark.unit
def test_clip_reader_keeping_running_adds_no_stall_to_a_mixer_input():
    from haybale_audio.dsp.buffer import PullBuffer

    reader_cls = importlib.import_module("haybale_audio.nodes.clip_player")._ClipReader
    ends: list[int] = []
    reader = reader_cls(
        _clip(0.5, 24000, rate=24000), 128, keep_running=True, on_clip_end=lambda: ends.append(1)
    )
    mixer_input = PullBuffer(48000, 2, 256, prefill_blocks=8)
    for tick in range(1200):  # about 6.4 s of 48 kHz ticks, a 24 kHz block for each
        if tick == 600:
            assert reader.play(_clip(0.5, 12000, rate=24000))
        mixer_input.write(reader.read_block())
        mixer_input.read(256)

    assert mixer_input.restarts == 0
    assert len(ends) == 2, "each clip's end is reported once"
