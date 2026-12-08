"""FileBlockReader and BlockWriter: round trip, looping, format checks."""

from __future__ import annotations

import numpy as np
import pytest
import soundfile as sf

from haybale_audio.io.files import BlockWriter, FileBlockReader
from haybale_audio.value import AudioBlock

pytestmark = pytest.mark.unit


def _tone(channels: int, frames: int) -> np.ndarray:
    return (np.sin(np.arange(frames) / 10.0)[None, :] * np.linspace(0.1, 0.5, channels)[:, None]).astype(
        np.float32
    )


def test_writer_then_reader_round_trips(tmp_path):
    path = tmp_path / "out" / "tone.wav"
    data = _tone(2, 1000)
    writer = BlockWriter(path)
    for start in range(0, 1000, 256):
        writer.write(AudioBlock(np.ascontiguousarray(data[:, start : start + 256]), 48000))
    writer.close()
    assert writer.frames_written == 1000

    reader = FileBlockReader(path, 256)
    blocks = []
    while (block := reader.read_block()) is not None:
        blocks.append(block)
    reader.close()
    assert [b.frames for b in blocks] == [256, 256, 256, 232], "the last block is the remainder"
    assert (blocks[0].channels, blocks[0].sample_rate) == (2, 48000)
    np.testing.assert_array_equal(np.concatenate([b.data for b in blocks], axis=1), data)


def test_mp3_round_trips_lossy(tmp_path):
    path = tmp_path / "tone.mp3"
    writer = BlockWriter(path)
    writer.write(AudioBlock(_tone(2, 4800), 48000))
    writer.close()

    reader = FileBlockReader(path, 512)
    block = reader.read_block()
    reader.close()
    assert block is not None
    assert (block.channels, block.sample_rate, block.frames) == (2, 48000, 512)


def test_reader_loops(tmp_path):
    path = tmp_path / "short.wav"
    sf.write(str(path), _tone(1, 300).T, 44100, subtype="FLOAT")
    reader = FileBlockReader(path, 256, loop=True)
    blocks = [reader.read_block() for _ in range(5)]
    assert None not in blocks
    frames = [b.frames for b in blocks if b is not None]
    reader.close()
    assert frames == [256, 44, 256, 44, 256]
