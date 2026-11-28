"""AudioDevicesState — the app-wide owner of this machine's audio device list and its health."""

from __future__ import annotations

import logging
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from nicegui import core

from haybale_audio.io.device import DEFAULT_DEVICE
from haybale_audio.io.devices import DeviceEntry, Kind, label, match
from haybale_audio.io.sound_system import sound_system
from haybale_audio.io.streams import DeviceWatch, SoundSystem
from haybale_audio.manager.device_list import (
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
#: The device watch's thread name.
WATCH_THREAD = "audio-device-watch"
#: The longest name a device may have.
MAX_NAME = 64


@dataclass(frozen=True)
class Listing:
    """The ``kind`` devices the sound system listed at one check, and the one System default opens."""

    entries: tuple[DeviceEntry, ...]
    default: DeviceEntry | None


@state(
    label="Audio devices",
    description="This machine's audio devices: their names, and whether each works now",
)
class AudioDevicesState(AppState):
    """Owns this machine's device list and watches the sound system for devices coming and going.

    One per app, shared by every session. From the first time anything reads the devices, a thread
    of its own lists them whenever the sound system reports a change (JACK on Linux), and every
    ``Device watch`` seconds looks for a sound server that started or stopped. Each change is
    published as a payload-free ``AudioDevicesChanged`` scheduled onto the event loop; ``health``
    reads the last listing, so drawing never lists devices.
    """

    def __init__(self) -> None:
        super().__init__()
        self.system: Callable[[], SoundSystem] = sound_system
        """Returns the sound system to list the devices of: the one for this computer."""
        self.watch_s: Callable[[], float] = _watch_from_settings
        """Seconds between checks for a sound server that started or stopped."""
        self.list_path: Callable[[], Path] = device_list_path
        """Returns where the device list lives."""
        self.device_list_error: str | None = None
        """Why the device list could not be read, or ``None``."""
        self.stale = False
        """Whether the last refresh could not read the devices again (PortAudio, a device in use)."""
        self._lock = threading.RLock()
        self._listings: dict[Kind, Listing] = {}
        self._devices: dict[str, AudioDevice] = {}
        self._devices_stamp: tuple[str, int, int] | None = None
        self._watching = False
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._disabled = False
        self._poke = threading.Event()
        """Set by the sound system's watch when a device may have come or gone."""

    def on_disable(self) -> None:
        self._disabled = True
        self._stop_watch()

    # -- the device list -----------------------------------------------------------------

    def devices(self) -> dict[str, AudioDevice]:
        """This machine's devices, by name; ``{}`` if the list cannot be read (``device_list_error``)."""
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

        Raises:
            Refusal: The name is empty, taken or ``System default``, the device names neither an
                input nor an output, or the list cannot be read.
        """
        name = device.name
        if not name.strip() or name != name.strip() or not name.isprintable():
            raise Refusal("A device needs a name, without spaces at its start or end.")
        if len(name) > MAX_NAME:
            raise Refusal(f"A device name has at most {MAX_NAME} characters.")
        if name.casefold() == DEFAULT_DEVICE.casefold():
            raise Refusal(f"'{DEFAULT_DEVICE}' is the device the sound system chooses: choose another name.")
        if device.input is None and device.output is None:
            raise Refusal(f"Device '{name}' needs an input or an output.")
        devices = self.devices()
        if self.device_list_error is not None:
            raise Refusal(f"The device list cannot be read: {self.device_list_error}")
        if name in devices and name != replaces:
            raise Refusal(f"A device named '{name}' already exists.")
        kept = [d for n, d in devices.items() if n not in (name, replaces)]
        save_devices(self.list_path(), [*kept, device])
        self._changed()

    def delete_device(self, name: str) -> None:
        """Remove ``name`` from the device list; nothing happens if it is not there."""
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
        current = system.refresh()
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
        return DeviceHealth("closed", text)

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
        return DeviceHealth("closed", label(listing.default, kind, sys.platform))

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
        """List both directions' devices; publish a change when they differ from the last listing."""
        listings: dict[Kind, Listing] = {}
        for kind in KINDS:
            entries, default = system.entries(kind)
            listings[kind] = Listing(tuple(entries), default)
        with self._lock:
            changed = listings != self._listings
            self._listings = listings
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

    def _check(self, system: SoundSystem) -> None:
        try:
            self._list(system)
        except Exception:
            logger.exception("listing the sound devices failed")

    def _changed(self) -> None:
        """Publish ``AudioDevicesChanged`` on the event loop; dropped while no loop runs or unbound.

        Called from the watch thread and under locks, so it only schedules.
        """
        if not hasattr(self, "_dispatcher"):
            return  # not bound to an app (a standalone instance): nobody to tell
        loop = core.loop
        if loop is None or not loop.is_running():
            return
        loop.call_soon_threadsafe(self._signal_emit, AudioDevicesChanged())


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
