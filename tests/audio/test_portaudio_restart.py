"""PortAudio's device list is never read while another thread restarts PortAudio (#641).

A query between ``_terminate`` and ``_initialize`` crashes the process with a segmentation fault,
not an exception (the macOS nightly in #600); a fake ``sounddevice`` notes each query made then.
"""

from __future__ import annotations

import sys
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest

from haybale_audio.io import portaudio_system
from haybale_audio.io.portaudio_system import PortAudioInputBackend, PortAudioOutputBackend, PortAudioSystem

pytestmark = pytest.mark.unit

#: Seconds PortAudio stays down unless a query arrives meanwhile. A query that waits for the restart
#: never arrives, so a passing run waits this long: there is nothing to wait for (``tests/README.md``,
#: *Waiting*). A query that does not wait arrives within it.
DOWN_S = 0.2

_DEVICES = [
    {"name": "Speakers", "index": 0, "hostapi": 0, "max_input_channels": 0, "max_output_channels": 2},
    {"name": "Microphone", "index": 1, "hostapi": 0, "max_input_channels": 1, "max_output_channels": 0},
]
for _device in _DEVICES:
    _device["default_samplerate"] = 48000.0
_HOST_APIS = [{"name": "Core Audio", "default_input_device": 1, "default_output_device": 0}]


class _Stream:
    """A blocking stream that never has room or input, so the fallback's thread only waits."""

    latency = 0.01
    write_available = 0
    read_available = 0

    def __init__(self, **kwargs: Any) -> None: ...
    def start(self) -> None: ...
    def stop(self) -> None: ...
    def close(self) -> None: ...


class _PortAudioError(Exception):
    """Stands in for ``sounddevice.PortAudioError``."""


class _RestartingPortAudio:
    """Stands in for ``sounddevice``: two devices, and a restart that stays down for ``DOWN_S``.

    ``down_queries`` lists each query made while it is down; the first one ends the restart's wait.
    """

    PortAudioError = _PortAudioError
    OutputStream = _Stream
    InputStream = _Stream

    def __init__(self) -> None:
        self.down = False
        self.restarting = threading.Event()
        self._queried = threading.Event()
        self.down_queries: list[str] = []
        self.default = type("Default", (), {"device": (1, 0)})()

    def _terminate(self) -> None:
        self.down = True
        self.restarting.set()
        self._queried.wait(DOWN_S)

    def _initialize(self) -> None:
        self.down = False

    def query_hostapis(self, index: int | None = None) -> Any:
        self._note("query_hostapis")
        return list(_HOST_APIS) if index is None else _HOST_APIS[index]

    def query_devices(self, device: int | str | None = None, kind: str | None = None) -> Any:
        self._note("query_devices")
        if device is None and kind is None:
            return list(_DEVICES)
        if device is None:
            return _DEVICES[0 if kind == "output" else 1]
        if isinstance(device, str):
            found = [d for d in _DEVICES if device in str(d["name"])]
            if not found:
                raise ValueError(f"No device named {device!r}")
            return found[0]
        return _DEVICES[device]

    def _note(self, query: str) -> None:
        if self.down:
            self.down_queries.append(query)
        self._queried.set()


def _open_output() -> Any:
    return PortAudioOutputBackend().open("Speakers", 48000, 2)


def _open_input() -> Any:
    return PortAudioInputBackend().open("Microphone", 48000, 1, 256, lambda data, overflowed, missed: None)


@pytest.mark.parametrize(
    "query",
    [
        lambda: PortAudioSystem().entries("output")[0],  # empty if listing failed
        lambda: PortAudioOutputBackend().device_info("Speakers"),
        lambda: PortAudioInputBackend().device_info("Microphone"),
        _open_output,
        _open_input,
    ],
    ids=["device list", "output info", "input info", "output open", "input open"],
)
def test_no_device_query_runs_while_portaudio_restarts(
    monkeypatch: pytest.MonkeyPatch, query: Callable[[], Any]
) -> None:
    """A query asked during a restart waits for it: the watch thread lists the devices while the
    refresh button, a revive or another watch restarts PortAudio (#641).

    A passing run waits ``DOWN_S``, the fake restart's negative window: the query that waits for
    the restart never arrives during it, so there is nothing to wait for.
    """
    sd = _RestartingPortAudio()
    monkeypatch.setitem(sys.modules, "sounddevice", sd)
    monkeypatch.setattr(portaudio_system, "rt_library", lambda: None)  # the blocking streams
    with ThreadPoolExecutor(2) as pool:
        restart = pool.submit(PortAudioSystem().refresh, idle=True)
        assert sd.restarting.wait(10.0)
        asked = pool.submit(query)
        assert restart.result(10.0) is True
        result = asked.result(10.0)
    if hasattr(result, "close"):
        result.close()
    assert result, "the query answered"
    assert sd.down_queries == []
