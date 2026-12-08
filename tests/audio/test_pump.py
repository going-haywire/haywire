"""BlockPump: pacing, end of source, stop, errors."""

from __future__ import annotations

import threading

import pytest

from haybale_audio.emitter import BlockPump
from haybale_audio.value import AudioBlock

pytestmark = pytest.mark.unit


def _run(produce, **kwargs):
    seen, ended = [], threading.Event()
    result = {}

    def on_end(error):
        result["error"] = error
        ended.set()

    pump = BlockPump(produce, lambda block, number, seconds: seen.append((number, seconds)), on_end)
    pump.start()
    return pump, seen, ended, result


class _RecordingStop(threading.Event):
    """The pump's stop event, logging each timed wait the pump asks for into *log*."""

    def __init__(self, log: list) -> None:
        super().__init__()
        self._log = log

    def wait(self, timeout=None):
        self._log.append(("wait", timeout))
        return super().wait(timeout)


def test_error_from_produce_is_reported():
    def produce():
        raise RuntimeError("disk gone")

    _, _, ended, result = _run(produce)
    assert ended.wait(10)
    assert str(result["error"]) == "disk gone"


def test_unpaced_delivers_each_block_as_soon_as_it_is_produced():
    long_block = AudioBlock.silence(1, 480_000, 48000)  # 10 s: a paced pump would wait 10 s per block
    left = [long_block] * 5
    log: list[tuple[str, float | None]] = []
    seen: list[int] = []
    ended = threading.Event()
    pump = BlockPump(
        lambda: left.pop() if left else None,
        lambda block, number, seconds: seen.append(number),
        lambda error: ended.set(),
        paced=False,
    )
    pump._stop = _RecordingStop(log)
    pump.start()
    assert ended.wait(10)
    assert seen == [0, 1, 2, 3, 4]
    assert log == [], "an unpaced pump never sleeps: the source keeps the time"
