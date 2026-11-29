"""Device In and Device Out name managed devices: the menus, what opens and the badge, on a fake system."""

from __future__ import annotations

import gc
import importlib
import threading
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest

from haybale_audio.io.device import DEFAULT_DEVICE, DeviceInput
from haybale_audio.manager import badge as badge_module
from haybale_audio.manager.badge import DEVICE_WARNING, AudioDeviceBadge
from haybale_audio.manager.device_list import AudioDevice
from haybale_audio.states.devices_state import AudioDevicesState
from haywire.api import NodeWarning, Refusal
from tests.audio.test_audio_devices_state import BUILT_IN, HEADSET, FakeSystem
from tests.audio.test_device_in import FakeInputBackend
from tests.conftest import make_node

pytestmark = pytest.mark.unit


@pytest.fixture
def system() -> FakeSystem:
    return FakeSystem(BUILT_IN, HEADSET)


@pytest.fixture
def state(tmp_path: Path, system: FakeSystem, monkeypatch: pytest.MonkeyPatch):
    """A state without its watch thread: each change comes from the test's thread, drawn when it returns.

    The watch thread refreshes the badges too, and a refresh while another thread draws leaves
    the draw to that thread, so the test could look before it lands. The watch has its own tests
    (``test_audio_devices_state.py``); a thread playing it here is the overtake test's.
    """
    state = AudioDevicesState()
    state.system = lambda: system
    state.watch_s = lambda: 60.0
    state.list_path = lambda: tmp_path / "audio-devices.toml"
    monkeypatch.setattr(state, "_start_watch", lambda: None)
    yield state
    state.on_disable()


@pytest.fixture
def app_state(state: AudioDevicesState, monkeypatch: pytest.MonkeyPatch) -> AudioDevicesState:
    """Make ``state`` the app's: what the nodes, their menus and their badges find."""
    container = SimpleNamespace(get=lambda cls: state if cls is AudioDevicesState else None)
    monkeypatch.setattr(badge_module, "get_library_state_container", lambda: container)
    return state


# -- the Device menu -----------------------------------------------------------------------


def test_the_menu_offers_system_default_and_the_devices_added_with_that_side(state) -> None:
    state.save_device(AudioDevice("Headset", input=HEADSET, output=HEADSET))
    state.save_device(AudioDevice("Speakers", output=BUILT_IN))
    state.save_device(AudioDevice("Away", input="Gone Mic"))
    menu = state.menu("input")
    assert list(menu) == [DEFAULT_DEVICE, "Away", "Headset"], "Speakers has no input"
    assert menu[DEFAULT_DEVICE].startswith(f"{DEFAULT_DEVICE} — 2 in")
    assert menu["Headset"].startswith("Headset — 2 in"), "the user's name, with what it delivers"
    assert menu["Away"] == "Away (not plugged in)"
    assert list(state.menu("output")) == [DEFAULT_DEVICE, "Headset", "Speakers"]


def test_the_menu_keeps_a_saved_name_that_is_no_device_here_marked(state) -> None:
    assert state.menu("input", HEADSET)[HEADSET] == f"{HEADSET} (not added in Audio devices)"
    assert state.menu("input", "Desk mic")["Desk mic"] == "Desk mic (not added here)"


# -- what a node opens -----------------------------------------------------------------------


def test_an_added_device_opens_what_the_sound_system_lists_for_it(state, system) -> None:
    state.save_device(AudioDevice("Headset", input=HEADSET))
    assert state.resolve("Headset", "input") == HEADSET
    assert state.resolve(DEFAULT_DEVICE, "input") is None
    system.devices[1] = f"{HEADSET} 2"
    state.refresh()
    assert state.resolve("Headset", "input") == f"{HEADSET} 2", "a number at the end is the same device"


@pytest.mark.parametrize(
    ("name", "kind", "message"),
    [
        ("Headset", "output", "has no output on this machine"),
        ("Away", "input", "is not plugged in"),
        ("Desk mic", "input", "is not added on this machine"),
    ],
)
def test_a_device_that_cannot_open_is_refused_with_its_health(state, name, kind, message) -> None:
    state.save_device(AudioDevice("Headset", input=HEADSET))
    state.save_device(AudioDevice("Away", input="Gone Mic"))
    with pytest.raises(Refusal, match=message):
        state.resolve(name, kind)


def test_a_saved_machine_name_still_opens_and_says_it_is_not_added(state) -> None:
    assert state.resolve(HEADSET, "input") == HEADSET
    health = state.health(HEADSET, "input")
    assert (health.state, health.reason) == ("not added", f"'{HEADSET}' is not added in Audio devices")


# -- watching health and the names in use -----------------------------------------------------


def test_health_listeners_hear_every_change_and_are_held_weakly(state, system) -> None:
    heard: list[str] = []

    class Listener:
        def changed(self) -> None:
            heard.append("bound")

    listener = Listener()
    state.watch_health(listener.changed)
    unwatch = state.watch_health(lambda: heard.append("plain"))
    state.save_device(AudioDevice("Headset", input=HEADSET))
    assert heard == ["bound", "plain"]
    del listener
    gc.collect()
    unwatch()
    state.save_device(AudioDevice("Mic", input=BUILT_IN))
    assert heard == ["bound", "plain"], "a deleted listener and an unwatched one hear nothing"


def test_unadded_lists_the_names_nodes_use_that_are_no_device(state) -> None:
    state.save_device(AudioDevice("Headset", input=HEADSET))

    class User:
        pass

    users = [User() for _ in range(4)]
    state.note_use(users[0], HEADSET, "input")
    state.note_use(users[1], HEADSET, "output")
    state.note_use(users[2], "Headset", "input")
    state.note_use(users[3], DEFAULT_DEVICE, "output")
    assert state.unadded() == {HEADSET: ("input", "output")}
    state.note_use(users[0], None, "input")
    del users[1]
    gc.collect()
    assert state.unadded() == {}


# -- the badge --------------------------------------------------------------------------------


class _Wrapper:
    """A node's wrapper: its warnings, and how often the node was redrawn for other reasons."""

    def __init__(self) -> None:
        self.warnings: list[NodeWarning] = []
        self.redraws = 0

    def replace_warnings(self, kind: str, warnings: Any) -> bool:
        new = [w for w in self.warnings if w.kind != kind] + list(warnings)
        changed, self.warnings = new != self.warnings, new
        return changed

    def redraw(self) -> None:
        self.redraws += 1


def _badged(state: AudioDevicesState, device: str, kind: Any = "input") -> tuple[AudioDeviceBadge, _Wrapper]:
    wrapper = _Wrapper()
    node = SimpleNamespace(wrapper=wrapper)
    badge = AudioDeviceBadge(node, kind, lambda: device, lambda: state)
    badge.start()
    assert wrapper.warnings == [], "no badge before the graph assembles: nothing reads the devices yet"
    badge.refresh()
    return badge, wrapper


def test_the_badge_shows_why_the_device_does_not_work_and_follows_it(state, system) -> None:
    state.save_device(AudioDevice("Headset", input=HEADSET))
    badge, wrapper = _badged(state, "Headset")
    assert wrapper.warnings == []
    system.unplug(HEADSET)
    state.refresh()
    assert [(w.kind, w.message) for w in wrapper.warnings] == [
        (DEVICE_WARNING, f"{HEADSET} is not plugged in")
    ]
    system.plug(HEADSET)
    state.refresh()
    assert wrapper.warnings == []
    badge.stop()


def test_the_badge_of_a_machine_name_says_to_add_it_until_it_is_added(state) -> None:
    badge, wrapper = _badged(state, HEADSET)
    assert [w.message for w in wrapper.warnings] == [f"'{HEADSET}' is not added in Audio devices"]
    assert state.unadded() == {HEADSET: ("input",)}
    state.save_device(AudioDevice(HEADSET, input=HEADSET))
    assert wrapper.warnings == [], "added under the same text: the graph needs no change"
    badge.stop()
    state.delete_device(HEADSET)
    assert state.unadded() == {}, "a stopped badge is no user"


def test_the_node_is_redrawn_when_its_menu_changes_but_its_badge_does_not(state) -> None:
    """The Device menu of every view of the node (card, promoted setting, panel) reads it again."""
    state.save_device(AudioDevice("Headset", input=HEADSET))
    badge, wrapper = _badged(state, "Headset")
    state.refresh()
    assert wrapper.redraws == 0, "nothing the node shows changed"
    state.save_device(AudioDevice("Desk", input=BUILT_IN))
    assert wrapper.warnings == []
    assert wrapper.redraws == 1, "a device added: the menu offers it"
    state.delete_device("Headset")
    assert [w.message for w in wrapper.warnings] == ["'Headset' is not added on this machine"]
    assert wrapper.redraws == 1, "the badge changed, which redraws the node already"
    badge.stop()


def test_a_refresh_on_the_watch_thread_does_not_overtake_a_newer_one(state, monkeypatch) -> None:
    """The watch thread's refresh, read before a device was added, applies before the newer one.

    The watch thread calls the badge too (its first change, when the watch starts). Two refreshes
    at once must not interleave: the older one would draw its older menu after the newer one,
    and redraw the node a second time for one change. Nor may the newer one wait for the older:
    a validation batch refreshes the badge holding the lock the older one's redraw needs.
    """
    state.save_device(AudioDevice("Headset", input=HEADSET))
    badge, wrapper = _badged(state, "Headset")
    read, release = threading.Event(), threading.Event()
    menu = state.menu

    def held_menu(*args: Any) -> dict[str, str]:
        drawn = menu(*args)
        if threading.current_thread() is watch:
            read.set()
            release.wait(timeout=30.0)  # the menu read before the device is added; outlasts the join below
        return drawn

    monkeypatch.setattr(state, "menu", held_menu)
    watch = threading.Thread(target=badge.refresh)
    watch.start()
    assert read.wait(timeout=5.0)
    adding = threading.Thread(target=state.save_device, args=(AudioDevice("Desk", input=BUILT_IN),))
    adding.start()
    adding.join(timeout=5.0)
    assert not adding.is_alive(), "a refresh while another draws leaves the draw to it, without waiting"
    assert wrapper.redraws == 0, "not drawn yet: the watch thread is still drawing"
    release.set()
    watch.join(timeout=5.0)
    adding.join(timeout=5.0)
    assert wrapper.redraws == 1, "one device added: one redraw"
    assert "Desk" in (badge._menu or {}), "the newest menu is the one drawn"
    badge.stop()


def test_system_default_without_a_device_is_badged(state, system) -> None:
    system.devices.clear()
    _badge, wrapper = _badged(state, DEFAULT_DEVICE, "output")
    assert [w.message for w in wrapper.warnings] == ["the sound system has no output device now"]


# -- the nodes --------------------------------------------------------------------------------


def _context(pin: str) -> MagicMock:
    ctx = MagicMock()
    ctx.control_pin = pin
    return ctx


def _device_in(graph: Any, monkeypatch: pytest.MonkeyPatch, backend: FakeInputBackend) -> Any:
    mod = importlib.import_module("haybale_audio.nodes.device_in")
    monkeypatch.setattr(
        mod,
        "DeviceInput",
        lambda device, rate, channels, block_size: DeviceInput(device, rate, channels, block_size, backend),
    )
    return make_node(graph, mod.DeviceInNode.class_identity.registry_key, position=(0, 0)).node


def _subscribed(node: Any) -> None:
    cb = importlib.import_module("haybale_audio.types.callback").AUDIO_CALLBACK
    node.value = lambda port_id: {"edge": cb(name="listener")} if port_id == "callbacks" else None


@pytest.mark.integration
def test_device_in_records_from_the_device_added_under_its_name(
    graph_with_library_system, app_state, monkeypatch
) -> None:
    app_state.save_device(AudioDevice("Headset", input=HEADSET))
    backend = FakeInputBackend()
    node = _device_in(graph_with_library_system, monkeypatch, backend)
    assert list(node.recording.__class__.device.widget_config["properties"]["options"](node.recording)) == [
        DEFAULT_DEVICE,
        "Headset",
    ]
    node.recording.device = "Headset"
    _subscribed(node)
    assert node.worker(_context("start")) == "started"
    assert backend.opened is not None
    assert backend.opened[0] == HEADSET
    node.worker(_context("stop"))


@pytest.mark.integration
def test_device_in_refuses_a_device_not_added_here_and_badges_it(
    graph_with_library_system, app_state, monkeypatch
) -> None:
    backend = FakeInputBackend()
    node = _device_in(graph_with_library_system, monkeypatch, backend)
    node.recording.device = "Desk mic"  # the setting's change draws the badge
    assert [w.message for w in node.wrapper.state.warnings] == ["'Desk mic' is not added on this machine"]
    _subscribed(node)
    with pytest.raises(Refusal, match="Add it in Audio devices"):
        node.worker(_context("start"))
    assert backend.stream is None
    assert node.ports["status"].get_value().startswith("Error: Device 'Desk mic'")


@pytest.mark.integration
def test_a_graph_saved_with_a_machine_name_opens_it_and_clears_the_status(
    graph_with_library_system, app_state, monkeypatch
) -> None:
    from haywire.core.graph.base import BaseGraph
    from haywire.core.graph.scheduler import SyncScheduler

    saved = _device_in(graph_with_library_system, monkeypatch, FakeInputBackend())
    saved.recording.device = HEADSET  # what graphs saved before devices were added
    saved.ports["status"].set_value("Listening 2 ch at 48000 Hz, lost 3")
    data = graph_with_library_system.to_dict()

    graph = BaseGraph(filestem="Reopened", validation_scheduler=SyncScheduler())
    assert graph.load_from_dict(data)
    cls = importlib.import_module("haybale_audio.nodes.device_in").DeviceInNode
    (wrapper,) = graph.get_node_wrappers_by_type(cls.class_identity.registry_key)
    node = wrapper.node
    assert isinstance(node, cls)
    assert str(node.recording.device) == HEADSET, "the graph needs no change"
    assert node.ports["status"].get_value() == "Idle", "the last session's numbers are not kept"
    node.on_assembly()
    assert [w.message for w in wrapper.state.warnings] == [f"'{HEADSET}' is not added in Audio devices"]

    backend = FakeInputBackend()
    monkeypatch.setattr(
        importlib.import_module("haybale_audio.nodes.device_in"),
        "DeviceInput",
        lambda device, rate, channels, block_size: DeviceInput(device, rate, channels, block_size, backend),
    )
    _subscribed(node)
    assert node.worker(_context("start")) == "started"
    assert backend.opened is not None
    assert backend.opened[0] == HEADSET
    node.worker(_context("stop"))


class _RunningLoop:
    """The studio's event loop, running what is scheduled onto it at once."""

    def is_running(self) -> bool:
        return True

    def call_soon_threadsafe(self, callback: Any, *args: Any) -> None:
        callback(*args)


@pytest.mark.integration
def test_a_graph_opened_in_the_studio_shows_its_badges_before_it_assembles(
    graph_with_library_system, app_state, monkeypatch
) -> None:
    from haywire.core.graph.base import BaseGraph
    from haywire.core.graph.scheduler import SyncScheduler

    saved = _device_in(graph_with_library_system, monkeypatch, FakeInputBackend())
    saved.recording.device = HEADSET
    data = graph_with_library_system.to_dict()

    monkeypatch.setattr(badge_module.core, "loop", _RunningLoop())
    graph = BaseGraph(filestem="Opened", validation_scheduler=SyncScheduler())
    assert graph.load_from_dict(data)
    cls = importlib.import_module("haybale_audio.nodes.device_in").DeviceInNode
    (wrapper,) = graph.get_node_wrappers_by_type(cls.class_identity.registry_key)
    assert [w.message for w in wrapper.state.warnings] == [f"'{HEADSET}' is not added in Audio devices"]


@pytest.mark.integration
def test_device_out_plays_on_the_device_added_under_its_name(
    graph_with_library_system, app_state, monkeypatch
) -> None:
    mod = importlib.import_module("haybale_audio.nodes.device_out")
    opened: list[Any] = []

    class _Output:
        def __init__(self, device: Any, prefill: int, latency: Any = None) -> None:
            opened.append(device)
            self.error = None
            self.depth = 0

        def write(self, block: Any) -> None:
            pass

        def close(self) -> None:
            pass

    monkeypatch.setattr(mod, "DeviceOutput", _Output)
    monkeypatch.setattr(mod, "status_text", lambda out: "Playing")
    app_state.save_device(AudioDevice("Speakers", output=BUILT_IN))
    node = make_node(graph_with_library_system, mod.DeviceOutNode.class_identity.registry_key).node
    assert isinstance(node, mod.DeviceOutNode)
    node.output.device = "Speakers"
    assert node.worker(_context("write"), audio=object()) == "next"
    assert opened == [BUILT_IN]
    app_state.delete_device("Speakers")
    assert [w.message for w in node.wrapper.state.warnings] == ["'Speakers' is not added on this machine"]


@pytest.mark.integration
def test_a_node_made_outside_an_open_graph_reads_no_devices(
    graph_with_library_system, app_state, system, monkeypatch
) -> None:
    """The docs command makes every node: none may start the manager's watch."""
    _device_in(graph_with_library_system, monkeypatch, FakeInputBackend())
    assert system.listed == 0
    assert app_state.notices_changes is False
