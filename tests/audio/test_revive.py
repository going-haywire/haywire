"""Reviving a silent device: once by itself, and on request; through ``pactl`` on Linux (a fake one
here), by opening the stream again under PortAudio; on fake sound systems.
"""

from __future__ import annotations

import importlib
import os
import stat
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest

from haybale_audio.io import pulse
from haybale_audio.io.device import DeviceInput, own_lines
from haybale_audio.io.jack_system import JackSystem
from haybale_audio.io.lines import DeviceAbsent
from haybale_audio.manager.device_list import AudioDevice
from haybale_audio.states.devices_state import AudioDevicesState
from haywire.api import Refusal
from tests.audio.test_audio_devices_state import HEADSET
from tests.audio.test_device_in import FakeInputBackend, FakeInputStream
from tests.audio.test_lines import _Plugged
from tests.wait import wait_until

pytestmark = pytest.mark.unit

HEADSET_SOURCE = "alsa_input.usb-HP__Inc_HyperX_Virtual_Surround_Sound_00000000-00.analog-stereo"
HEADSET_SINK = "alsa_output.usb-HP__Inc_HyperX_Virtual_Surround_Sound_00000000-00.analog-stereo"

#: ``pactl list sources`` as PipeWire's Pulse layer prints it (cut short), in the C locale.
SOURCES = f"""Source #70
\tState: SUSPENDED
\tName: alsa_output.pci-0000_00_1f.3.analog-stereo.monitor
\tDescription: Monitor of Built-in Audio Analog Stereo
\tProperties:
\t\tnode.name = "alsa_output.pci-0000_00_1f.3.analog-stereo"
Source #71
\tState: SUSPENDED
\tName: alsa_input.pci-0000_00_1f.3.analog-stereo
\tDescription: Built-in Audio Analog Stereo
Source #11840
\tState: RUNNING
\tName: {HEADSET_SOURCE}
\tDescription: {HEADSET}
\tProperties:
\t\tdevice.description = "HyperX Virtual Surround Sound"
"""
SINKS = f"""Sink #11839
\tState: RUNNING
\tName: {HEADSET_SINK}
\tDescription: {HEADSET}
"""


# -- pactl ----------------------------------------------------------------------------------


class FakeRun:
    """Stands in for ``run_pactl``: answers ``list`` with the listings above, records every call."""

    def __init__(self, sources: str = SOURCES, sinks: str = SINKS) -> None:
        self.calls: list[list[str]] = []
        self.listings = {"sources": sources, "sinks": sinks}

    def __call__(self, args: list[str]) -> str:
        self.calls.append(args)
        return self.listings[args[1]] if args[0] == "list" else ""


def test_the_pulse_name_is_the_one_whose_description_is_the_jack_name() -> None:
    assert pulse.pulse_name("input", HEADSET, FakeRun()) == HEADSET_SOURCE
    assert pulse.pulse_name("output", HEADSET, FakeRun()) == HEADSET_SINK
    assert pulse.pulse_name("input", "Built-in Audio Analog Stereo", FakeRun()).startswith("alsa_input.pci")


def test_a_device_pactl_does_not_list_once_is_never_guessed() -> None:
    with pytest.raises(Refusal, match="lists no source named 'USB Microphone'"):
        pulse.pulse_name("input", "USB Microphone", FakeRun())
    twice = FakeRun(sinks=SINKS + SINKS.replace("#11839", "#11900"))
    with pytest.raises(Refusal, match="lists 2 sinks named"):
        pulse.pulse_name("output", HEADSET, twice)


def test_suspend_and_resume_suspends_then_resumes_the_device(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pulse, "SUSPENDED_S", 0.0)
    run = FakeRun()
    pulse.suspend_and_resume("input", HEADSET, run)
    assert run.calls == [
        ["list", "sources"],
        ["suspend-source", HEADSET_SOURCE, "1"],
        ["suspend-source", HEADSET_SOURCE, "0"],
    ]


@pytest.fixture
def fake_pactl(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A ``pactl`` on ``PATH`` that writes each call, with its locale, to the log it returns.

    ``FAKE_PACTL_FAIL`` in its environment makes it fail as without a Pulse server.
    """
    folder = tmp_path / "bin"
    folder.mkdir()
    log = tmp_path / "pactl.log"
    (tmp_path / "sources.txt").write_text(SOURCES)
    script = folder / "pactl"
    script.write_text(
        "#!/bin/sh\n"
        f'echo "LC_ALL=$LC_ALL $*" >> "{log}"\n'
        'if [ -n "$FAKE_PACTL_FAIL" ]; then echo "Connection failure: Connection refused" >&2; exit 1; fi\n'
        f'if [ "$1" = list ]; then cat "{tmp_path / "sources.txt"}"; fi\n'
    )
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", f"{folder}{os.pathsep}{os.environ.get('PATH', '')}")
    monkeypatch.setattr(pulse, "SUSPENDED_S", 0.0)
    return log


def test_jack_revives_a_device_through_pactl_in_the_c_locale(fake_pactl: Path) -> None:
    assert JackSystem().revive("input", HEADSET) is True, "revived in place: its stream runs again"
    assert fake_pactl.read_text().splitlines() == [
        "LC_ALL=C list sources",
        f"LC_ALL=C suspend-source {HEADSET_SOURCE} 1",
        f"LC_ALL=C suspend-source {HEADSET_SOURCE} 0",
    ]


def test_without_a_pulse_server_the_revive_says_what_pactl_said(
    fake_pactl: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_PACTL_FAIL", "1")
    with pytest.raises(Refusal, match="pactl list failed: Connection failure: Connection refused"):
        JackSystem().revive("input", HEADSET)
    assert len(fake_pactl.read_text().splitlines()) == 1, "nothing is suspended"


def test_without_pactl_the_revive_says_so(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(Refusal, match="pactl is not installed"):
        JackSystem().revive("output", HEADSET)


# -- the manager ----------------------------------------------------------------------------


@pytest.fixture
def system() -> _Plugged:
    return _Plugged(HEADSET)


@pytest.fixture
def state(tmp_path: Path, system: _Plugged, monkeypatch: pytest.MonkeyPatch) -> Iterator[AudioDevicesState]:
    """A state without its watch thread; a device is silent after 0.2 s, a revive waits 0.5 s."""
    monkeypatch.setattr(importlib.import_module("haybale_audio.io.lines"), "NO_AUDIO_SECONDS", 0.2)
    monkeypatch.setattr(importlib.import_module("haybale_audio.states.devices_state"), "REVIVE_WAIT_S", 0.5)
    state = AudioDevicesState()
    state.system = lambda: system
    state.watch_s = lambda: 60.0
    state.grace_s = lambda: 0.0
    state.list_path = lambda: tmp_path / "audio-devices.toml"
    monkeypatch.setattr(state, "_start_watch", lambda: None)
    state.save_device(AudioDevice("Headset", input=HEADSET))
    yield state
    state.on_disable()


class Recording:
    """A Device In on the Headset, read on a thread of its own as a running graph does; ``feeding``
    makes the device deliver a block every 20 ms.
    """

    def __init__(self, state: AudioDevicesState, backend: FakeInputBackend) -> None:
        self.backend = backend
        self.device = DeviceInput(lines=state.lines, resolve=lambda: state.resolve("Headset", "input"))
        self.device.open()
        self.feeding = threading.Event()
        self._done = threading.Event()
        self._threads = [
            threading.Thread(target=self._read, daemon=True),
            threading.Thread(target=self._feed, daemon=True),
        ]
        for thread in self._threads:
            thread.start()

    @property
    def stream(self) -> FakeInputStream:
        assert self.backend.stream is not None
        return self.backend.stream

    def _read(self) -> None:
        while self.device.read() is not None:
            pass

    def _feed(self) -> None:
        while not self._done.wait(0.02):
            if self.feeding.is_set() and self.stream.state == "started":
                self.stream.feed(0.1)

    def close(self) -> None:
        self._done.set()
        self.device.close()
        for thread in self._threads:
            thread.join(timeout=2.0)


@pytest.fixture
def recording(state: AudioDevicesState, system: _Plugged) -> Iterator[Recording]:
    recording = Recording(state, system.in_backend)
    yield recording
    recording.close()


def _reason(state: AudioDevicesState) -> str:
    return state.health("Headset", "input").reason


def test_a_device_that_opens_silent_is_revived_once_and_works(state, system, recording) -> None:
    heard: list[str] = []
    state.watch_health(lambda: heard.append(_reason(state)))
    system.revive_result = True
    system.on_revive = lambda kind, device: recording.feeding.set()  # the revive wakes it up
    assert wait_until(lambda: state.health("Headset", "input").state == "working" and system.revived)
    assert set(system.revived) == {("input", HEADSET)}, "only the device whose Line went silent"
    assert any(reason.endswith(": silent, reviving") for reason in heard), "health showed the revive"
    assert not state.unhealthy()


def test_a_device_is_revived_again_each_time_it_goes_silent_after_working(state, system, recording) -> None:
    system.revive_result = True
    system.on_revive = lambda kind, device: recording.feeding.set()
    assert wait_until(lambda: state.health("Headset", "input").state == "working" and system.revived)
    recording.feeding.clear()  # silent again
    assert wait_until(lambda: len(system.revived) == 2)
    assert wait_until(lambda: state.health("Headset", "input").state == "working")


def test_a_revive_that_fails_says_why_and_is_not_tried_again_by_itself(state, system, recording) -> None:
    system.revive_result = Refusal("pactl is not installed")
    assert wait_until(lambda: "revive failed" in _reason(state))
    health = state.health("Headset", "input")
    assert health.state == "silent"
    assert not health.reviving
    assert ": silent, revive failed: pactl is not installed. " in health.reason
    threading.Event().wait(0.8)  # the Line stays silent, and reports so
    assert system.revived == [("input", HEADSET)], "no loop"
    system.revive_result = True
    system.on_revive = lambda kind, device: recording.feeding.set()
    state.revive("Headset", "input")  # the button
    assert wait_until(lambda: state.health("Headset", "input").state == "working")
    assert len(system.revived) == 2


def test_a_revive_after_which_the_device_stays_silent_has_failed(state, system, recording) -> None:
    system.revive_result = True  # revived, but no audio comes
    assert wait_until(lambda: "revive failed" in _reason(state))
    assert ": silent, revive failed: it still delivers no audio. " in _reason(state)
    assert system.revived == [("input", HEADSET)]


def test_under_portaudio_the_revive_opens_the_stream_again(state, system, recording) -> None:
    state.reads_again = True  # macOS and Windows: the devices are read again while no Line is open
    system.revive_result = False  # PortAudio: open it again
    first = recording.stream
    line = recording.device.line
    assert wait_until(lambda: system.in_backend.stream is not first), "its user opened the device again"
    assert line is not None
    assert line.closed
    assert "opened again to revive it" in line.lost_text
    assert system.restarts == [True], "read again while no Line was open, without a look for one"
    recording.feeding.set()
    assert wait_until(lambda: state.health("Headset", "input").state == "working")
    assert system.revived == [("input", HEADSET)], "the new Line is not revived again"


def test_under_portaudio_on_linux_the_devices_are_not_read_again(state, system, recording) -> None:
    state.reads_again = False  # Linux
    system.revive_result = False
    first = recording.stream
    assert wait_until(lambda: system.in_backend.stream is not first)
    assert system.restarts == [], "restarting PortAudio on Linux can abort the process"


def test_reopen_holds_users_back_until_the_devices_are_read_again() -> None:
    backend = FakeInputBackend()
    lines = own_lines(input_backend=backend)
    first = DeviceInput(lines=lines, resolve=lambda: HEADSET)
    first.open()
    line = first.line
    assert line is not None
    refused: list[str] = []

    def between() -> None:
        other = DeviceInput(lines=lines, resolve=lambda: HEADSET)
        other.open()
        refused.append(other.waiting or "")
        other.close()

    generation = lines.generation
    lines.reopen(line, between)
    assert line.closed
    assert refused == [f"The input device '{HEADSET}' is being opened again."]
    assert lines.generation > generation, "waiting users try again"
    second = DeviceInput(lines=lines, resolve=lambda: HEADSET)
    second.open()
    assert second.line is not None
    assert second.line is not line, "a new Line"
    second.close()
    first.close()


def test_only_a_device_in_use_and_silent_can_be_revived(state, system) -> None:
    with pytest.raises(Refusal, match="not in use"):
        state.revive("Headset", "input")
    assert system.revived == [], "a device no Line uses is never probed"
    recording = Recording(state, system.in_backend)
    try:
        recording.feeding.set()
        assert wait_until(lambda: recording.device.line is not None and recording.device.line.cycled)
        with pytest.raises(Refusal, match="delivers audio: no revive needed"):
            state.revive("Headset", "input")
    finally:
        recording.close()
    assert system.revived == []


def test_a_device_absent_is_waited_for_not_revived(state, system) -> None:
    system.devices.remove(HEADSET)
    with pytest.raises(DeviceAbsent):
        state.resolve("Headset", "input")
    assert system.revived == []
