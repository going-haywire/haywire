"""FileBlockReader and BlockWriter: round trip, looping, MP3 decoding, format checks."""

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


@pytest.fixture
def vbr_mp3(tmp_path):
    """A 1 s mono tone written as #643's reproduction does: libsndfile writes variable bitrate."""
    if "MP3" not in sf.available_formats():
        pytest.skip("this soundfile's libsndfile cannot write MP3")
    path = tmp_path / "vbr.mp3"
    t = np.arange(44100) / 44100
    sf.write(
        str(path),
        (0.4 * np.sin(2 * np.pi * 330 * t)).astype(np.float32),
        44100,
        format="MP3",
        subtype="MPEG_LAYER_III",
    )
    return path


def test_blocks_of_a_variable_bitrate_mp3_are_its_whole_decode(vbr_mp3):
    """Read in blocks through soundfile, a VBR MP3 comes back garbled: the File Player cracked (#643)."""
    whole, _ = sf.read(str(vbr_mp3), dtype="float32", always_2d=True)
    reader = FileBlockReader(vbr_mp3, 256)
    blocks = []
    while (block := reader.read_block()) is not None:
        blocks.append(block)
    reader.close()

    frames = whole.shape[0]
    assert [b.frames for b in blocks] == [256] * (frames // 256) + [frames % 256], "the last is the rest"
    np.testing.assert_array_equal(np.concatenate([b.data for b in blocks], axis=1), whole.T)


def test_an_mp3_loops_to_its_first_block_as_decoded(vbr_mp3):
    """A looping MP3, served from memory, starts its second pass with the file's first block."""
    whole, _ = sf.read(str(vbr_mp3), dtype="float32", always_2d=True)
    frames = whole.shape[0]
    passes = frames // 256 + 1
    reader = FileBlockReader(vbr_mp3, 256, loop=True)
    blocks = [reader.read_block() for _ in range(passes + 2)]
    reader.close()
    assert None not in blocks
    assert [b.frames for b in blocks if b is not None][passes - 1 :] == [frames % 256, 256, 256]

    again = blocks[passes]
    assert again is not None
    np.testing.assert_array_equal(again.data, whole[:256].T)


def test_reader_loops(tmp_path):
    path = tmp_path / "short.wav"
    sf.write(str(path), _tone(1, 300).T, 44100, subtype="FLOAT")
    reader = FileBlockReader(path, 256, loop=True)
    blocks = [reader.read_block() for _ in range(5)]
    assert None not in blocks
    frames = [b.frames for b in blocks if b is not None]
    reader.close()
    assert frames == [256, 44, 256, 44, 256]


def test_reader_of_empty_file_ends_even_when_looping(tmp_path):
    path = tmp_path / "empty.wav"
    sf.write(str(path), np.zeros((0, 1), np.float32), 48000, subtype="FLOAT")
    reader = FileBlockReader(path, 256, loop=True)
    assert reader.read_block() is None
    reader.close()


def test_writer_rejects_a_changed_format(tmp_path):
    writer = BlockWriter(tmp_path / "a.wav")
    writer.write(AudioBlock.silence(2, 8, 48000))
    with pytest.raises(ValueError, match="2 ch at 48000 Hz"):
        writer.write(AudioBlock.silence(1, 8, 48000))
    writer.close()


def test_writer_rejects_unknown_extension(tmp_path):
    with pytest.raises(ValueError, match=r"\.xyz"):
        BlockWriter(tmp_path / "a.xyz").write(AudioBlock.silence(1, 8, 48000))
