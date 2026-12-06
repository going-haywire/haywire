"""The audio device manager's state: the device list, health and the device watch, on a fake sound system."""

from __future__ import annotations

import threading
from collections.abc import Callable
from pathlib import Path

import pytest

from haybale_audio.io.device import DEFAULT_DEVICE
from haybale_audio.io.devices import DeviceEntry, Kind, match
from haybale_audio.io.streams import InputBackend, OutputBackend
from haybale_audio.manager.device_list import AudioDevice, DeviceListError, load_devices, save_devices
from haybale_audio.states.devices_state import WATCH_THREAD, AudioDevicesState
from haywire.api import Refusal
from tests.wait import wait_until

pytestmark = pytest.mark.unit

HEADSET = "HyperX Virtual Surround Sound Analog Stereo"
BUILT_IN = "Built-in Audio Analog Stereo"
#: The device list with no device added: System default alone, built in.
BUILTIN = {DEFAULT_DEVICE: AudioDevice(DEFAULT_DEVICE)}


def entry(name: str, index: int = 0, *, offered: bool = True) -> DeviceEntry:
    return DeviceEntry(index, name, "JACK", 2, 2, 48000, False, offered)


class FakeWatch:
    def __init__(self, on_change: Callable[[], None]) -> None:
        self.on_change = on_change
        self.alive = True
        self.closed = False

    def close(self) -> None:
        self.alive = False
        self.closed = True

    def stop_server(self) -> None:
        """The sound server stops: the watch dies and says so."""
        self.alive = False
        self.on_change()


class FakeSystem:
    """A sound system listing ``devices`` in both directions; System default is the first."""

    def __init__(self, *devices: str, can_watch: bool = True) -> None:
        self.devices = list(devices)
        self.can_watch = can_watch
        self.refreshes = True
        self.restarts: list[bool] = []
        """Each refresh, with whether the caller knew no stream was open (``idle``)."""
        self.watches: list[FakeWatch] = []
        self.listed = 0
        self.revived: list[tuple[Kind, str]] = []
        """Each revive asked for: the direction and the device."""
        self.revive_result: bool | Exception = Refusal("this sound system cannot revive")
        """What ``revive`` returns (``True`` in place, ``False`` open again), or raises."""
        self.on_revive: Callable[[Kind, str], None] | None = None
        """Called at each revive, as the device would respond to it."""
        self.output: OutputBackend | None = None
        """The backend output Lines open; ``None`` for a test whose manager opens no stream."""
        self.input: InputBackend | None = None
        """The backend input Lines open; ``None`` for a test whose manager opens no stream."""
        self._lock = threading.Lock()

    def entries(self, kind: Kind) -> tuple[list[DeviceEntry], DeviceEntry | None]:
        with self._lock:
            self.listed += 1
            entries = [entry(name, index) for index, name in enumerate(self.devices)]
        return entries, entries[0] if entries else None

    def refresh(self, *, idle: bool = False) -> bool:
        self.restarts.append(idle)
        return self.refreshes

    def watch(self, on_change: Callable[[], None]) -> FakeWatch | None:
        if not self.can_watch:
            return None
        watch = FakeWatch(on_change)
        self.watches.append(watch)
        return watch

    def revive(self, kind: Kind, device: str) -> bool:
        self.revived.append((kind, device))
        if self.on_revive is not None:
            self.on_revive(kind, device)
        if isinstance(self.revive_result, Exception):
            raise self.revive_result
        return self.revive_result

    def plug(self, name: str) -> None:
        self.devices.append(name)
        if self.watches:
            self.watches[-1].on_change()

    def unplug(self, name: str) -> None:
        self.devices.remove(name)
        if self.watches:
            self.watches[-1].on_change()

    def output_backend(self, *, python_callbacks: bool = False) -> OutputBackend:
        if self.output is None:
            raise AssertionError("the manager opens no stream")
        return self.output

    def input_backend(self, *, python_callbacks: bool = False) -> InputBackend:
        self.python_callbacks = python_callbacks
        if self.input is None:
            raise AssertionError("the manager opens no stream")
        return self.input


@pytest.fixture
def system() -> FakeSystem:
    return FakeSystem(BUILT_IN, HEADSET)


@pytest.fixture
def make_state(tmp_path: Path, system: FakeSystem):
    states: list[AudioDevicesState] = []

    def make(watch_s: float = 60.0) -> AudioDevicesState:
        state = AudioDevicesState()
        state.system = lambda: system
        state.watch_s = lambda: watch_s
        state.list_path = lambda: tmp_path / "audio-devices.toml"
        states.append(state)
        return state

    yield make
    for state in states:
        state.on_disable()


# -- the device list file -------------------------------------------------------------------


def test_device_list_keeps_each_side_and_the_file_comments(tmp_path: Path) -> None:
    path = tmp_path / "audio-devices.toml"
    path.write_text("# my studio\n")
    save_devices(path, [AudioDevice("Desk mic", input=HEADSET), AudioDevice("Speakers", output=BUILT_IN)])
    assert load_devices(path) == {
        **BUILTIN,
        "Desk mic": AudioDevice("Desk mic", HEADSET, None),
        "Speakers": AudioDevice("Speakers", None, BUILT_IN),
    }
    save_devices(path, [AudioDevice("Desk mic", input=HEADSET, output=HEADSET)])
    assert load_devices(path) == {**BUILTIN, "Desk mic": AudioDevice("Desk mic", HEADSET, HEADSET)}
    assert path.read_text().startswith("# my studio")


def test_a_missing_device_list_has_system_default_alone(tmp_path: Path) -> None:
    assert load_devices(tmp_path / "nothing.toml") == BUILTIN


@pytest.mark.parametrize(
    "text",
    [
        "devices = 3\n",
        "[devices]\nmic = 3\n",
        "[devices.mic]\n",
        "[devices.mic]\ninput = 3\n",
        "[devices.mic\n",
        '[devices."System default"]\noutput = "x"\n',
    ],
)
def test_a_malformed_device_list_names_its_file(tmp_path: Path, text: str) -> None:
    path = tmp_path / "audio-devices.toml"
    path.write_text(text)
    with pytest.raises(DeviceListError, match="audio-devices.toml"):
        load_devices(path)


# -- adding, editing and removing a device ------------------------------------------------


def test_save_device_adds_renames_and_removes(make_state) -> None:
    state = make_state()
    state.save_device(AudioDevice("Desk mic", input=HEADSET))
    state.save_device(AudioDevice("Headset", input=HEADSET, output=HEADSET), replaces="Desk mic")
    assert list(state.devices()) == [DEFAULT_DEVICE, "Headset"]
    state.delete_device("Headset")
    assert state.devices() == BUILTIN


@pytest.mark.parametrize(
    "device",
    [
        AudioDevice("", input=HEADSET),
        AudioDevice(" Mic", input=HEADSET),
        AudioDevice("system default", input=HEADSET),
        AudioDevice("x" * 65, input=HEADSET),
        AudioDevice("Mic"),
    ],
)
def test_save_device_refuses_a_device_graphs_could_not_name(make_state, device: AudioDevice) -> None:
    state = make_state()
    with pytest.raises(Refusal):
        state.save_device(device)
    assert state.devices() == BUILTIN


def test_save_device_refuses_a_name_taken(make_state) -> None:
    state = make_state()
    state.save_device(AudioDevice("Mic", input=HEADSET))
    with pytest.raises(Refusal):
        state.save_device(AudioDevice("Mic", input=BUILT_IN))
    assert state.devices()["Mic"].input == HEADSET


def test_save_device_refuses_while_the_list_cannot_be_read(make_state, tmp_path: Path) -> None:
    state = make_state()
    (tmp_path / "audio-devices.toml").write_text("[devices.mic\n")
    with pytest.raises(Refusal):
        state.save_device(AudioDevice("Mic", input=HEADSET))
    assert (tmp_path / "audio-devices.toml").read_text() == "[devices.mic\n"


def test_devices_reads_the_file_again_once_it_changed(make_state, tmp_path: Path) -> None:
    state = make_state()
    assert state.devices() == BUILTIN
    save_devices(tmp_path / "audio-devices.toml", [AudioDevice("Mic", input=HEADSET)])
    assert list(state.devices()) == [DEFAULT_DEVICE, "Mic"]


# -- health -------------------------------------------------------------------------------


def test_an_added_device_that_is_listed_is_closed(make_state) -> None:
    state = make_state()
    state.save_device(AudioDevice("Headset", input=HEADSET, output=HEADSET))
    for kind in ("input", "output"):
        health = state.health("Headset", kind)
        assert (health.state, health.healthy) == ("closed", True)
        assert HEADSET in health.reason


def test_a_name_this_machine_has_not_added_is_not_added(make_state) -> None:
    state = make_state()
    state.save_device(AudioDevice("Mic", input=HEADSET))
    assert state.health("Speakers", "output").state == "not added"
    assert state.health("Mic", "output").state == "not added", "Mic has no output on this machine"


def test_an_added_device_the_sound_system_does_not_list_is_not_plugged_in(make_state, system) -> None:
    state = make_state()
    state.save_device(AudioDevice("Mic", input="USB Microphone Mono"))
    health = state.health("Mic", "input")
    assert (health.state, health.healthy) == ("not plugged in", False)
    assert "USB Microphone Mono" in health.reason
    assert state.unhealthy()


def test_a_device_listed_again_under_a_number_is_found(make_state, system) -> None:
    state = make_state()
    state.save_device(AudioDevice("Headset", input=HEADSET))
    system.devices = [BUILT_IN, f"{HEADSET} 2"]
    state.refresh()
    health = state.health("Headset", "input")
    assert health.state == "closed"
    assert f"{HEADSET} 2" in health.reason


def test_a_device_list_that_cannot_be_read_is_an_error_for_every_device(make_state, tmp_path: Path) -> None:
    state = make_state()
    (tmp_path / "audio-devices.toml").write_text("[devices.mic\n")
    assert state.health("Mic", "input").state == "error"
    assert state.unhealthy()
    assert state.device_list_error is not None


def test_system_default_is_the_device_the_sound_system_chooses(make_state, system) -> None:
    state = make_state()
    health = state.health(DEFAULT_DEVICE, "output")
    assert health.state == "closed"
    assert BUILT_IN in health.reason
    system.devices = []
    state.refresh()
    assert state.health(DEFAULT_DEVICE, "output").state == "not plugged in"


def test_a_refresh_is_not_undone_by_an_older_listing_of_the_watch(make_state, system, monkeypatch) -> None:
    """The watch thread lists, a refresh lists and stores, then the watch stores: the refresh's stays."""
    listed, release = threading.Event(), threading.Event()
    entries = system.entries

    def held_on_the_watch(kind: Kind) -> tuple[list[DeviceEntry], DeviceEntry | None]:
        result = entries(kind)
        if threading.current_thread().name == WATCH_THREAD and kind == "output" and not listed.is_set():
            listed.set()  # the watch has listed both directions; it stores once released
            release.wait(timeout=5.0)
        return result

    monkeypatch.setattr(system, "entries", held_on_the_watch)
    state = make_state()
    assert state.health(DEFAULT_DEVICE, "output").state == "closed"  # starts the watch
    assert listed.wait(timeout=5.0)
    system.devices = []
    state.refresh()
    release.set()
    state.on_disable()  # joins the watch thread: its listing is stored, or dropped
    assert state.health(DEFAULT_DEVICE, "output").state == "not plugged in"


def test_system_default_alone_is_healthy(make_state, system) -> None:
    system.devices = []
    state = make_state()
    assert not state.unhealthy(), "System default needs no setup: no dot for it"


# -- matching a saved name --------------------------------------------------------------------


def test_match_takes_the_exact_name_first() -> None:
    entries = [entry(f"{HEADSET} 2"), entry(HEADSET)]
    assert match(HEADSET, entries) == entries[1]


def test_match_takes_the_one_name_alike_but_its_number() -> None:
    assert match(HEADSET, [entry(BUILT_IN), entry(f"{HEADSET} 2")]) == entry(f"{HEADSET} 2")
    assert match(f"{HEADSET} 2", [entry(HEADSET)]) == entry(HEADSET)


def test_match_never_guesses_between_two() -> None:
    assert match(HEADSET, [entry(f"{HEADSET} 2"), entry(f"{HEADSET} 3")]) is None


def test_match_leaves_out_entries_not_offered() -> None:
    assert match(HEADSET, [entry(HEADSET, offered=False)]) is None


# -- the watch --------------------------------------------------------------------------------


def test_the_watch_lists_again_when_the_sound_system_reports_a_change(make_state, system) -> None:
    state = make_state()
    state.save_device(AudioDevice("Mic", input="USB Microphone Mono"))
    changes: list[bool] = []
    state._changed = lambda: changes.append(True)
    state.entries("input")  # the first read starts the watch
    assert wait_until(lambda: state.notices_changes and system.watches)
    assert wait_until(lambda: state.entries("input"))
    changes.clear()
    system.plug("USB Microphone Mono")
    assert wait_until(lambda: state.health("Mic", "input").state == "closed")
    assert changes
    system.unplug("USB Microphone Mono")
    assert wait_until(lambda: state.health("Mic", "input").state == "not plugged in")


def test_the_watch_starts_again_when_the_sound_server_stops(make_state, system) -> None:
    state = make_state()
    state.entries("input")  # the first read starts the watch
    assert wait_until(lambda: len(system.watches) == 1)
    system.watches[0].stop_server()
    assert wait_until(lambda: len(system.watches) == 2), "a new watch on the sound system now serving"
    assert system.watches[0].alive is False


def test_without_a_watch_the_sound_system_is_looked_at_on_every_check(make_state, system) -> None:
    system.can_watch = False
    state = make_state(watch_s=0.01)
    state.entries("input")  # the first read starts the watch
    assert wait_until(lambda: system.listed >= 6), "both directions listed on three checks"
    assert not state.notices_changes
    system.can_watch = True
    assert wait_until(lambda: state.notices_changes), "a JACK server that started is watched"


def test_stopping_the_watch_closes_it(make_state, system) -> None:
    state = make_state()
    state.entries("input")  # the first read starts the watch
    assert wait_until(lambda: system.watches)
    state.on_disable()
    assert system.watches[0].closed
    assert not state.notices_changes


def test_a_refresh_that_cannot_read_the_devices_again_marks_them_stale(make_state, system) -> None:
    state = make_state()
    system.refreshes = False
    state.refresh()
    assert state.stale
    system.refreshes = True
    state.refresh()
    assert not state.stale


def test_nothing_is_watched_before_the_devices_are_read(make_state, system) -> None:
    state = make_state()
    state.save_device(AudioDevice("Mic", input=HEADSET))
    assert not system.watches, "enabling the state (docs, tests) grabs no sound-system client"


def test_a_disabled_state_starts_no_watch(make_state, system) -> None:
    state = make_state()
    state.on_disable()
    state.entries("input")
    assert not system.watches


def test_starting_or_stopping_to_watch_is_a_change(make_state, system) -> None:
    state = make_state()
    changes: list[bool] = []
    state._changed = lambda: changes.append(True)
    state._watch(system)
    assert changes == [True], "an editor drawn before the watch ran learns that refresh is not needed"
    state._watch(system)
    assert changes == [True], "still watching: no change"
    system.can_watch = False
    state._watch(system)
    assert changes == [True, True]


def test_the_python_callbacks_setting_reaches_the_input_backend(make_state, system, monkeypatch) -> None:
    from haybale_audio.states import devices_state

    state = make_state()
    system.input = object()  # never opened: the test asks for the backend alone
    monkeypatch.setattr(devices_state, "_python_callbacks_from_settings", lambda: True)
    state.lines._input_backend()
    assert system.python_callbacks is True
    monkeypatch.setattr(devices_state, "_python_callbacks_from_settings", lambda: False)
    state.lines._input_backend()
    assert system.python_callbacks is False
