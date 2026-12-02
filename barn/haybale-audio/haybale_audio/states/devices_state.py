"""AudioDevicesState — the app-wide owner of this machine's audio device list and its health."""

from __future__ import annotations

import logging
import sys
import threading
import weakref
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from nicegui import core

from haybale_audio.io.device import DEFAULT_DEVICE
from haybale_audio.io.devices import DeviceEntry, Kind, label, match
from haybale_audio.io.lines import NO_AUDIO_SECONDS, DeviceAbsent, Line, Lines, silence_advice
from haybale_audio.io.sound_system import sound_system
from haybale_audio.io.streams import DeviceWatch, SoundSystem
from haybale_audio.manager.device_list import (
    DEFAULT_BUFFER_MS,
    MAX_BUFFER_MS,
    AudioDevice,
    DeviceListError,
    device_list_path,
    load_devices,
    save_devices,
)
from haybale_audio.manager.health import DeviceHealth
from haybale_audio.signals import AudioDevicesChanged
from haywire.api import Refusal
from haywire.api.workbench import AppState, state

logger = logging.getLogger(__name__)

KINDS: tuple[Kind, ...] = ("input", "output")
#: Seconds between device checks when the setting cannot be read.
DEFAULT_WATCH_S = 1.0
#: Seconds a Line stays open after its last user left, when the setting cannot be read.
DEFAULT_GRACE_S = 2.0
#: The device watch's thread name.
WATCH_THREAD = "audio-device-watch"
#: The longest name a device may have.
MAX_NAME = 64

#: Called after any change that may change a device's health.
HealthListener = Callable[[], None]


@dataclass(frozen=True)
class Listing:
    """The ``kind`` devices the sound system listed at one check, and the one System default opens."""

    entries: tuple[DeviceEntry, ...]
    default: DeviceEntry | None


@state(
    label="Audio devices",
    description=(
        "This machine's audio devices: their names, whether each works now, and one open stream per "
        "device shared by every node using it"
    ),
)
class AudioDevicesState(AppState):
    """Owns this machine's device list and watches the sound system for devices coming and going.

    One per app, shared by every session. From the first time anything reads the devices, a thread
    of its own lists them whenever the sound system reports a change (JACK on Linux), and every
    ``Device watch`` seconds looks for a sound server that started or stopped. Each change is
    published as a payload-free ``AudioDevicesChanged`` scheduled onto the event loop; ``health``
    reads the last listing, so drawing never lists devices.

    It keeps the open Lines (``lines``), one stream per device and direction, which Device In and
    Device Out take: a device with an open Line is ``working``, or ``silent`` once it delivers or
    takes no audio. Under PortAudio, which reports no devices coming or going, every check reads
    the devices again while no Line is open; it cannot while one is.
    """

    def __init__(self) -> None:
        super().__init__()
        self.system: Callable[[], SoundSystem] = sound_system
        """Returns the sound system to list the devices of: the one for this computer."""
        self.watch_s: Callable[[], float] = _watch_from_settings
        """Seconds between checks for a sound server that started or stopped."""
        self.grace_s: Callable[[], float] = _grace_from_settings
        """Seconds a Line stays open after its last user left."""
        self.reads_again: bool = not sys.platform.startswith("linux")
        """Whether a check reads the devices again while no Line is open, when the sound system
        reports no changes (PortAudio on macOS and Windows). Never on Linux: restarting PortAudio
        aborts the process once a JACK server it reached has gone
        (``.insights/project_portaudio_jack_on_pipewire.md``)."""
        self.list_path: Callable[[], Path] = device_list_path
        """Returns where the device list lives."""
        self.device_list_error: str | None = None
        """Why the device list could not be read, or ``None``."""
        self.stale = False
        """Whether the last refresh could not read the devices again (PortAudio, a device in use)."""
        self._lock = threading.RLock()
        self._listings: dict[Kind, Listing] = {}
        self._listing_reads = 0
        """How many listings were started; numbers each one, so an older one never replaces a newer."""
        self._listing_stored = 0
        """The number of the listing in ``_listings``."""
        self._devices: dict[str, AudioDevice] = {}
        self._devices_stamp: tuple[str, int, int] | None = None
        self._watching = False
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._disabled = False
        self._poke = threading.Event()
        """Set by the sound system's watch when a device may have come or gone."""
        self._listeners: list[weakref.WeakMethod[HealthListener] | HealthListener] = []
        self._used: weakref.WeakKeyDictionary[object, tuple[str, Kind]] = weakref.WeakKeyDictionary()
        self.lines = Lines(
            lambda: self.system().output_backend(),
            lambda: self.system().input_backend(),
            grace_s=lambda: self.grace_s(),
            on_changed=self._line_changed,
        )
        """The open Lines, one per device and direction, shared by every node using the device."""

    def on_disable(self) -> None:
        self._disabled = True
        self._stop_watch()
        self.lines.close_all()

    # -- the device list -----------------------------------------------------------------

    def devices(self) -> dict[str, AudioDevice]:
        """This machine's devices, by name, System default first; ``{}`` if the list cannot be read.

        Why it cannot be read is in ``device_list_error``.
        """
        path = self.list_path()
        try:
            stat = path.stat()
            stamp: tuple[str, int, int] | None = (str(path), stat.st_mtime_ns, stat.st_size)
        except OSError:
            stamp = None
        with self._lock:
            if stamp is not None and stamp == self._devices_stamp:
                return dict(self._devices)
        try:
            devices = load_devices(path)
        except DeviceListError as exc:
            with self._lock:
                self.device_list_error = str(exc)
                self._devices, self._devices_stamp = {}, None
            return {}
        with self._lock:
            self.device_list_error = None
            self._devices, self._devices_stamp = devices, stamp
        return dict(devices)

    def save_device(self, device: AudioDevice, *, replaces: str | None = None) -> None:
        """Write ``device`` to the device list; ``replaces`` names the device it renames.

        System default, built in, takes only its Device Buffer: saved with ``replaces`` System
        default, no sides and its own name.

        Raises:
            Refusal: The name is empty, taken or ``System default``, the device names neither an
                input nor an output, its Device Buffer is out of range, System default is renamed
                or given a side, or the list cannot be read.
        """
        name = device.name
        if device.buffer_ms is not None and not 0 <= device.buffer_ms <= MAX_BUFFER_MS:
            raise Refusal(f"The Device Buffer is from 0 to {MAX_BUFFER_MS} ms.")
        if replaces == DEFAULT_DEVICE:
            if not device.built_in or device.input is not None or device.output is not None:
                raise Refusal(f"'{DEFAULT_DEVICE}' is built in: only its Device Buffer can change.")
            self._write_devices(device, replaces)
            return
        if not name.strip() or name != name.strip() or not name.isprintable():
            raise Refusal("A device needs a name, without spaces at its start or end.")
        if len(name) > MAX_NAME:
            raise Refusal(f"A device name has at most {MAX_NAME} characters.")
        if name.casefold() == DEFAULT_DEVICE.casefold():
            raise Refusal(f"'{DEFAULT_DEVICE}' is the device the sound system chooses: choose another name.")
        if device.input is None and device.output is None:
            raise Refusal(f"Device '{name}' needs an input or an output.")
        if name in self.devices() and name != replaces:
            raise Refusal(f"A device named '{name}' already exists.")
        self._write_devices(device, replaces)

    def _write_devices(self, device: AudioDevice, replaces: str | None) -> None:
        devices = self.devices()
        if self.device_list_error is not None:
            raise Refusal(f"The device list cannot be read: {self.device_list_error}")
        kept = [d for n, d in devices.items() if n not in (device.name, replaces)]
        save_devices(self.list_path(), [*kept, device])
        self._changed()

    def delete_device(self, name: str) -> None:
        """Remove ``name`` from the device list; nothing happens if it is not there.

        Raises:
            Refusal: ``name`` is System default, which is built in.
        """
        if name == DEFAULT_DEVICE:
            raise Refusal(f"'{DEFAULT_DEVICE}' is built in and cannot be removed.")
        devices = self.devices()
        if name in devices:
            save_devices(self.list_path(), [d for n, d in devices.items() if n != name])
            self._changed()

    # -- what the sound system lists -------------------------------------------------------

    def entries(self, kind: Kind) -> list[DeviceEntry]:
        """The ``kind`` devices the device menus offer, as the last check listed them."""
        return [entry for entry in self._listing(kind).entries if entry.offered]

    def default_entry(self, kind: Kind) -> DeviceEntry | None:
        """The ``kind`` device System default opens, as the last check listed it; ``None`` if none."""
        return self._listing(kind).default

    @property
    def notices_changes(self) -> bool:
        """Whether the sound system reports devices plugged in or unplugged; otherwise refresh reads them."""
        with self._lock:
            return self._watching

    def refresh(self) -> None:
        """Read the devices again now, and publish a change (the refresh button)."""
        system = self.system()
        # While no Line is open PortAudio restarts without looking for open streams first.
        current = self.lines.when_idle(lambda: system.refresh(idle=True)) or system.refresh()
        with self._lock:
            self.stale = not current
        self._list(system, always=True)

    # -- health ---------------------------------------------------------------------------

    def health(self, name: str, kind: Kind) -> DeviceHealth:
        """Whether the device ``name`` (``System default`` included) works now as a ``kind``, and why not."""
        if name == DEFAULT_DEVICE:
            return self._default_health(kind)
        devices = self.devices()
        if self.device_list_error is not None:
            return DeviceHealth("error", f"device list: {self.device_list_error}")
        device = devices.get(name)
        if device is None:
            if match(name, list(self._listing(kind).entries)) is not None:
                return DeviceHealth("not added", f"'{name}' is not added in Audio devices")
            return DeviceHealth("not added", f"'{name}' is not added on this machine")
        system_name = device.system_name(kind)
        if system_name is None:
            return DeviceHealth("not added", f"'{name}' has no {kind} on this machine")
        entry = match(system_name, list(self._listing(kind).entries))
        if entry is None:
            return DeviceHealth("not plugged in", f"{system_name} is not plugged in")
        text = label(entry, kind, sys.platform)
        if entry.name != system_name:
            text = f"{text} (saved as '{system_name}')"
        return _line_health(self.lines.get(kind, entry.name), kind, text)

    def unhealthy(self) -> bool:
        """Whether the device list cannot be read, or a side of an added device does not work now."""
        devices = self.devices()
        if self.device_list_error is not None:
            return True
        return any(
            not self.health(device.name, kind).healthy
            for device in devices.values()
            for kind in KINDS
            if device.system_name(kind) is not None
        )

    def _default_health(self, kind: Kind) -> DeviceHealth:
        listing = self._listing(kind)
        if listing.default is None:
            return DeviceHealth("not plugged in", f"the sound system has no {kind} device now")
        text = label(listing.default, kind, sys.platform)
        return _line_health(self.lines.get(kind, listing.default.name), kind, text)

    # -- what the nodes use ---------------------------------------------------------------

    def menu(self, kind: Kind, current: str | None = None) -> dict[str, str]:
        """The Device menu of a ``kind`` node: each value a graph saves, with the text shown for it.

        System default first, then every added device with a ``kind`` side, by name. ``current``, a
        saved name that is neither (a machine name saved before devices were added, or a device not
        added on this machine), stays in the menu, marked as such.
        """
        options = {DEFAULT_DEVICE: _named_label(DEFAULT_DEVICE, self.default_entry(kind), kind)}
        entries = list(self._listing(kind).entries)
        devices = self.devices()
        for name in sorted(devices, key=str.casefold):
            system_name = devices[name].system_name(kind)
            if system_name is not None:
                options[name] = _named_label(name, match(system_name, entries), kind)
        if current and current not in options:
            known = match(current, entries) is not None
            options[current] = f"{current} ({'not added in Audio devices' if known else 'not added here'})"
        return options

    def entry_for(self, name: str | None, kind: Kind) -> DeviceEntry | None:
        """The listed ``kind`` entry the saved ``name`` opens now; ``None`` if none does.

        ``None`` or System default is the entry System default opens. A name that is not an added
        device is matched against what the sound system lists, as graphs saved before devices were
        added name the device itself.
        """
        if name is None or name == DEFAULT_DEVICE:
            return self.default_entry(kind)
        entries = list(self._listing(kind).entries)
        device = self.devices().get(name)
        if device is None:
            return match(name, entries)
        system_name = device.system_name(kind)
        return match(system_name, entries) if system_name is not None else None

    def resolve(self, name: str, kind: Kind) -> str:
        """The name a ``kind`` stream of the saved ``name`` opens now, System default's included.

        System default is the device it opens now, so its Line is that device's.

        Raises:
            DeviceAbsent: The device is not plugged in, or System default has no device now.
            Refusal: The device is not added on this machine, has no ``kind`` side, or the device
                list cannot be read.
        """
        name = name or DEFAULT_DEVICE
        entry = self.entry_for(name, kind)
        if entry is not None:
            return entry.name
        health = self.health(name, kind)
        if health.state == "not plugged in":
            raise DeviceAbsent(f"{health.reason[0].upper()}{health.reason[1:]}.")
        advice = {
            "not added": " Add it in Audio devices.",
            "not plugged in": " Plug it in, or press refresh in Audio devices.",
        }.get(health.state, "")
        raise Refusal(f"Device '{name}': {health.reason}.{advice}")

    def device_buffer_s(self, name: str) -> float | None:
        """The Device Buffer of the saved output ``name``, in seconds; ``None`` for the device's default.

        System default and names not added hold ``DEFAULT_BUFFER_MS``.
        """
        device = self.devices().get(name)
        buffer_ms = (
            device.buffer_ms if device is not None and device.buffer_ms is not None else DEFAULT_BUFFER_MS
        )
        return buffer_ms / 1000 if buffer_ms > 0 else None

    def watch_health(self, callback: HealthListener) -> Callable[[], None]:
        """Call ``callback`` after any change that may change a device's health; returns ``unwatch``.

        Called on the watch thread or the event loop, outside the state's lock, so it may call
        ``health``; it must not block. A bound method is held weakly, so a deleted node does not stay
        alive through it.
        """
        entry: weakref.WeakMethod[HealthListener] | HealthListener
        entry = weakref.WeakMethod(callback) if hasattr(callback, "__self__") else callback
        with self._lock:
            self._listeners.append(entry)

        def unwatch() -> None:
            with self._lock:
                if entry in self._listeners:
                    self._listeners.remove(entry)

        return unwatch

    def note_use(self, user: object, name: str | None, kind: Kind) -> None:
        """Record that ``user`` (a node's badge) uses the saved ``name`` as a ``kind``; ``None`` forgets it.

        ``unadded`` lists the names in use that are not added; ``user`` is held weakly.
        """
        with self._lock:
            before = self._used.get(user)
            if name is None:
                self._used.pop(user, None)
            else:
                self._used[user] = (name, kind)
            changed = before != self._used.get(user)
        if changed:
            self._signal()  # the editor's list of names to add; health itself did not change

    def unadded(self) -> dict[str, tuple[Kind, ...]]:
        """The names nodes use that are not added devices, by name, with the directions they are used in."""
        with self._lock:
            used = list(self._used.values())
        devices = self.devices()
        if self.device_list_error is not None:
            return {}
        names: dict[str, set[Kind]] = {}
        for name, kind in used:
            if name and name != DEFAULT_DEVICE and name not in devices:
                names.setdefault(name, set()).add(kind)
        return {
            name: tuple(kind for kind in KINDS if kind in names[name])
            for name in sorted(names, key=str.casefold)
        }

    # -- the watch ------------------------------------------------------------------------

    def _listing(self, kind: Kind) -> Listing:
        """The last listing of ``kind``; listed now when there is none yet. Starts the watch."""
        self._start_watch()
        with self._lock:
            listing = self._listings.get(kind)
        if listing is None:
            self._list(self.system())
            with self._lock:
                listing = self._listings.get(kind, Listing((), None))
        return listing

    def _list(self, system: SoundSystem, *, always: bool = False) -> None:
        """List both directions' devices; publish a change when they differ from the last listing.

        A listing read before the one already stored is dropped: the watch thread may list, then
        store only after a refresh listed and stored a newer one.
        """
        with self._lock:
            self._listing_reads += 1
            number = self._listing_reads
        listings: dict[Kind, Listing] = {}
        for kind in KINDS:
            entries, default = system.entries(kind)
            listings[kind] = Listing(tuple(entries), default)
        with self._lock:
            # Read before the one stored (the watch thread, overtaken by a refresh): out of date.
            outdated = number < self._listing_stored
            changed = not outdated and listings != self._listings
            if not outdated:
                self._listings, self._listing_stored = listings, number
        if changed or always:
            self._changed()

    def _start_watch(self) -> None:
        with self._lock:
            if self._disabled or (self._thread is not None and self._thread.is_alive()):
                return
            self._stop.clear()
            self._thread = threading.Thread(target=self._run_watch, name=WATCH_THREAD, daemon=True)
            self._thread.start()

    def _stop_watch(self) -> None:
        with self._lock:
            thread, self._thread = self._thread, None
        self._stop.set()
        self._poke.set()
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2.0)

    def _run_watch(self) -> None:
        """List the devices on every report of the sound system's watch, and check it every ``watch_s``."""
        watch: DeviceWatch | None = None
        try:
            while not self._stop.is_set():
                if watch is None or not watch.alive:
                    if watch is not None:
                        watch.close()
                    # Without a live watch every check looks again which sound system serves this
                    # computer: a JACK server may have started or stopped.
                    system = self.system()
                    watch = self._watch(system)
                    if watch is None and self.reads_again:
                        self._read_again(system)
                    self._check(system)
                if self._poke.wait(timeout=self.watch_s()):
                    self._poke.clear()
                    if self._stop.is_set():
                        return
                    if watch is not None and watch.alive:
                        self._check(system)
        finally:
            if watch is not None:
                watch.close()
            with self._lock:
                self._watching = False

    def _watch(self, system: SoundSystem) -> DeviceWatch | None:
        try:
            watch = system.watch(self._poke.set)
        except Exception:
            logger.exception("watching the sound devices failed")
            watch = None
        with self._lock:
            changed = self._watching != (watch is not None)
            self._watching = watch is not None
        if changed:
            self._changed()  # the editor says whether refresh is needed
        return watch

    def _read_again(self, system: SoundSystem) -> None:
        """Read the devices again while no Line is open (PortAudio: it cannot while a stream is)."""
        try:
            if self.lines.when_idle(lambda: system.refresh(idle=True)):
                with self._lock:
                    self.stale = False
        except Exception:
            logger.exception("reading the sound devices again failed")

    def _check(self, system: SoundSystem) -> None:
        try:
            self._list(system)
        except Exception:
            logger.exception("listing the sound devices failed")

    def _line_changed(self) -> None:
        """A Line opened, closed, went silent or works again: ``_changed``, on the event loop if one runs.

        Called on the thread of whoever took the Line, the Line's own or its grace timer, without a
        lock held; the listeners draw node badges, which the event loop does.
        """
        loop = core.loop
        if loop is not None and loop.is_running():
            loop.call_soon_threadsafe(self._changed)
        else:
            self._changed()

    def _changed(self) -> None:
        """Tell the health listeners, then publish ``AudioDevicesChanged`` (``_signal``).

        Called from the watch thread and the event loop, outside the state's lock. A waiting Device
        In or Device Out tries its Line again after it (``Lines.generation``).
        """
        self.lines.changed()
        with self._lock:
            entries = list(self._listeners)
        for entry in entries:
            callback = entry() if isinstance(entry, weakref.WeakMethod) else entry
            if callback is None:
                with self._lock:
                    if entry in self._listeners:
                        self._listeners.remove(entry)
                continue
            try:
                callback()
            except Exception:
                # Best effort: one listener's failure must not stop the others, or the watch.
                logger.exception("an audio device health listener failed")
        self._signal()

    def _signal(self) -> None:
        """Publish ``AudioDevicesChanged`` on the event loop; dropped while no loop runs or unbound.

        Only schedules, so any thread may call it.
        """
        if not hasattr(self, "_dispatcher"):
            return  # not bound to an app (a standalone instance): nobody to tell
        loop = core.loop
        if loop is None or not loop.is_running():
            return
        loop.call_soon_threadsafe(self._signal_emit, AudioDevicesChanged())


def _named_label(name: str, entry: DeviceEntry | None, kind: Kind) -> str:
    """The menu text of the device ``name`` that opens ``entry``: what it delivers, or why it can't."""
    if entry is None:
        return name if name == DEFAULT_DEVICE else f"{name} (not plugged in)"
    return label(entry, kind, sys.platform).replace(entry.name, name, 1)


def _line_health(line: Line | None, kind: Kind, text: str) -> DeviceHealth:
    """The health of a listed device whose ``kind`` Line is ``line``; ``text`` says what it delivers.

    A Line paused for its grace period neither plays nor records: the device is ``closed`` to its
    nodes, though its stream stays open.
    """
    if line is None or line.paused:
        return DeviceHealth("closed", text)
    if line.silent:
        what = "delivers" if kind == "input" else "takes"
        return DeviceHealth(
            "silent", f"{text}: {what} no audio for {NO_AUDIO_SECONDS:g} s. {silence_advice(kind)}"
        )
    return DeviceHealth("working", text)


def _grace_from_settings() -> float:
    from haybale_audio.settings.audio_settings import (
        AudioSettings,
    )  # reload: the settings class is looked up fresh

    try:
        return max(0.0, float(AudioSettings().grace_period_s))
    except Exception:
        # Best effort: a setting that cannot be read leaves the default grace period.
        logger.debug("grace_period_s unreadable; using %s", DEFAULT_GRACE_S, exc_info=True)
        return DEFAULT_GRACE_S


def _watch_from_settings() -> float:
    from haybale_audio.settings.audio_settings import (
        AudioSettings,
    )  # reload: the settings class is looked up fresh

    try:
        return max(0.2, float(AudioSettings().device_watch_s))
    except Exception:
        # Best effort: a setting that cannot be read leaves the default interval.
        logger.debug("device_watch_s unreadable; using %s", DEFAULT_WATCH_S, exc_info=True)
        return DEFAULT_WATCH_S
