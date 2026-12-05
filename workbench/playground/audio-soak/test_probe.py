"""The soak's JACK instruments against a fake JACK client: no sound server, no Linux needed.

    uv run pytest workbench/playground/audio-soak/test_probe.py -q

``CallbackProbe`` must time ``_JackInput._process`` and count the frames that reach
``InputLine._on_audio``; ``JackLoopback`` must find its clicks again through a device that passes
them through, as the PipeWire virtual source of ``linux_run.sh`` does.
"""

from __future__ import annotations

import sys
import threading
import time
import types
from pathlib import Path
from typing import Any

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import probe as probe_module  # noqa: E402
from probe import CallbackProbe, JackLoopback  # noqa: E402

DEVICE = "soak-loop"
CHANNELS = ("FL", "FR", "RL", "RR")


class FakePort:
    def __init__(self, name: str, is_input: bool) -> None:
        self.name = name
        self.shortname = name.split(":", 1)[1]
        self.is_input = is_input
        self.is_output = not is_input
        self.is_physical = False
        self.buffer = np.zeros(8192, dtype=np.float32)
        self.frames = 1024

    def get_array(self) -> np.ndarray:
        return self.buffer[: self.frames]


class FakePorts:
    def __init__(self, client: FakeClient, is_input: bool) -> None:
        self._client, self._is_input = client, is_input

    def register(self, short: str) -> FakePort:
        port = FakePort(f"{self._client.name}:{short}", self._is_input)
        self._client.own.append(port)
        return port


class FakeClient:
    """A JACK client: its ports, the callbacks it was given, the links it made."""

    def __init__(self, name: str, device_ports: list[FakePort]) -> None:
        self.name = name
        self.samplerate = 48000
        self.blocksize = 1024
        self.frames_since_cycle_start = 96
        self.own: list[FakePort] = []
        self.device_ports = device_ports
        self.inports = FakePorts(self, is_input=True)
        self.outports = FakePorts(self, is_input=False)
        self.process: Any = None
        self.links: list[tuple[str, str]] = []
        self.active = threading.Event()
        self.closed = False

    def get_ports(self, is_audio: bool = True) -> list[FakePort]:
        return [*self.device_ports, *self.own]

    def set_process_callback(self, callback: Any) -> None:
        self.process = callback

    def set_xrun_callback(self, callback: Any) -> None:
        pass

    def set_shutdown_callback(self, callback: Any) -> None:
        pass

    def set_port_connect_callback(self, callback: Any, only_available: bool = True) -> None:
        pass

    def activate(self) -> None:
        self.active.set()

    def deactivate(self) -> None:
        self.active.clear()

    def close(self) -> None:
        self.closed = True

    def connect(self, source: Any, destination: Any) -> None:
        name = lambda p: p if isinstance(p, str) else p.name  # noqa: E731
        self.links.append((name(source), name(destination)))


def device_ports() -> list[FakePort]:
    """A PipeWire virtual source as the JACK layer lists it: ``input_*`` in, ``capture_*`` out."""
    return [FakePort(f"{DEVICE}:input_{c}", is_input=True) for c in CHANNELS] + [
        FakePort(f"{DEVICE}:capture_{c}", is_input=False) for c in CHANNELS
    ]


@pytest.fixture
def fake_jack(monkeypatch: pytest.MonkeyPatch) -> list[FakeClient]:
    """``jack_system`` reaching a fake server; the clients it made, in order."""
    from haybale_audio.io import jack_system

    made: list[FakeClient] = []
    module = types.SimpleNamespace(CallbackExit=type("CallbackExit", (Exception,), {}))
    monkeypatch.setattr(jack_system, "_jack", lambda: module)

    def connect(name: str) -> FakeClient:
        client = FakeClient(name, device_ports())
        made.append(client)
        return client

    monkeypatch.setattr(jack_system, "connect", connect)
    return made


@pytest.fixture
def probe(monkeypatch: pytest.MonkeyPatch) -> CallbackProbe:
    """A probe whose wrappers are undone after the test."""
    from haybale_audio.io import jack_system, lines

    monkeypatch.setattr(jack_system._JackInput, "_process", jack_system._JackInput._process)
    monkeypatch.setattr(lines.InputLine, "_on_audio", lines.InputLine._on_audio)
    p = CallbackProbe()
    p.install_haybale()
    return p


def test_the_probe_times_jacks_callback_and_counts_the_lines_frames(fake_jack, probe):
    from haybale_audio.io import jack_system, lines

    line = lines.InputLine(("input", DEVICE), backend=None, grace_s=lambda: 1.0)  # type: ignore[arg-type]
    line.sample_rate = 48000
    client = jack_system.connect("Haywire Device In")
    stream = jack_system._JackInput(client, [f"{DEVICE}:capture_RR"], 256, line._on_audio)
    port = client.own[0]
    port.buffer[:1024] = 0.25

    client.process(1024)  # one period: four blocks of 256 reach the Line
    port.frames = 300
    client.process(300)  # a short period: one block, 44 frames kept for the next

    window = probe.take()
    assert probe.paths == {"jack"}
    assert probe.calls == 2
    assert window["cb_dur_us"]["n"] == 2
    assert window["cb_lag_ms"]["p50"] == pytest.approx(96 / 48000 * 1000)
    assert window["line_frames"] == 5 * 256
    assert window["line_count"] == 1
    assert window["line_rate"] == 48000
    assert line.block_frames == 256
    assert probe.take()["line_frames"] == 0  # a window counts only its own frames
    totals = probe.totals()
    assert totals["paths"] == ["jack"]
    assert totals["frames_per_call"] == [300, 1024]
    assert totals["lines"] == 1
    assert stream.latency == pytest.approx(1024 / 48000)


def test_the_jack_loopback_finds_its_clicks_through_the_device(fake_jack):
    delay = 3000  # frames from the device's output, through the "graph", back to its input
    loop = JackLoopback(DEVICE, ref=3, cap=0)
    loop.start()
    deadline = time.monotonic() + 5
    while not fake_jack and time.monotonic() < deadline:
        time.sleep(0.01)
    client = fake_jack[0]
    assert client.active.wait(5), loop.error
    assert client.name.startswith("Haywire")  # never listed as a device
    assert (f"{client.name}:click", f"{DEVICE}:input_RR") in client.links
    assert (f"{DEVICE}:capture_RR", f"{client.name}:ref") in client.links
    assert (f"{DEVICE}:capture_FL", f"{client.name}:cap") in client.links

    click, ref, cap = client.own
    played = np.zeros(48000 * 5, dtype=np.float32)
    period = 1024
    for k in range(len(played) // period - 1):
        at = k * period
        # The device passes what it was given one period ago; the graph's copy comes back later.
        ref.buffer[:period] = played[at - period : at] if at >= period else 0.0
        back = at - period - delay
        cap.buffer[:period] = played[back : back + period] if back >= 0 else 0.0
        client.process(period)
        played[at : at + period] = click.buffer[:period]
    time.sleep(0.5)  # the listening thread catches up
    loop.stop()

    totals = loop.totals()
    assert totals["error"] is None
    assert totals["clicks_sent"] >= 3
    assert totals["clicks_back"] >= 2
    assert totals["latency_ms"]["p50"] == pytest.approx(delay / 48000 * 1000, abs=0.1)
    assert client.closed


def test_the_jack_loopback_says_so_when_the_device_is_missing(fake_jack):
    loop = JackLoopback("no such device", ref=3, cap=0)
    loop.start()
    loop.stop()
    assert "no device 'no such device'" in (loop.totals()["error"] or "")


def test_auto_picks_jack_on_linux_only(monkeypatch):
    monkeypatch.setattr(probe_module.sys, "platform", "linux")
    assert probe_module.backend("auto") == "jack"
    monkeypatch.setattr(probe_module.sys, "platform", "darwin")
    assert probe_module.backend("auto") == "portaudio"
    assert probe_module.backend("jack") == "jack"
