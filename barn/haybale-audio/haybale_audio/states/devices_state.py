"""AudioDevicesState — the app-wide owner of this machine's audio device list and its health."""

from __future__ import annotations

import logging
import sys
import threading
import time
import weakref
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from nicegui import core

from haybale_audio.io.device import DEFAULT_DEVICE
from haybale_audio.io.devices import DeviceEntry, Kind, label, match
from haybale_audio.io.lines import (
    NO_AUDIO_SECONDS,
    DeviceAbsent,
    InputLine,
    InputUser,
    Line,
    LineKey,
    Lines,
    silence_advice,
)
from haybale_audio.io.monitor_users import ToneUser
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
#: Seconds a revive waits for the device to deliver or take audio again before it has failed.
REVIVE_WAIT_S = NO_AUDIO_SECONDS + 1.0
#: The revive's thread name.
REVIVE_THREAD = "audio-revive"
#: Seconds between a revive's looks at the device's Line while it waits.
REVIVE_POLL_S = 0.05
#: Seconds before a failed revive is tried again, while the Line stays silent; doubled after each
#: failure, up to ``REVIVE_RETRY_MAX_S``.
REVIVE_RETRY_S = 1.0
#: The longest wait between two tries of a revive.
REVIVE_RETRY_MAX_S = 30.0
#: Seconds ``on_disable`` waits for each revive thread to end: one look (``REVIVE_POLL_S``), unless
#: a call to the sound system holds it.
REVIVE_STOP_WAIT_S = 2.0

#: Seconds the test tone may hold its device's Line at most.
TONE_WAIT_S = 5.0

#: Called after any change that may change a device's health.
HealthListener = Callable[[], None]


@dataclass(frozen=True)
class Revive:
    """A revive of one device in one direction: under way, or failed and why."""

    failure: str | None = None
    """Why it failed; ``None`` while it is under way."""

    @property
    def reviving(self) -> bool:
        return self.failure is None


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

    A silent Line is revived (``revive``) each time it goes silent or opens silent, and on
    request: through JACK the sound system suspends and resumes the device (PipeWire's Pulse
    layer); under PortAudio the Line closes, the devices are read again if no other Line is open,
    and its users open the device again. Health says ``silent, reviving`` meanwhile, and why a
    revive failed. A failed revive is tried again while the device's Line stays open and silent,
    after ``REVIVE_RETRY_S``, doubled after each failure up to ``REVIVE_RETRY_MAX_S``; a request
    tries it at once.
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
        self._revives: dict[LineKey, Revive] = {}
        """The revives under way, and the ones that failed, by Line."""
        self._revive_tried: set[LineKey] = set()
        """The Lines revived since they last worked: a revive under way tries them again itself."""
        self._revive_wakes: dict[LineKey, threading.Event] = {}
        """A revive's wake-up while it waits to try again, by Line: set, it tries at once."""
        self._revive_threads: set[threading.Thread] = set()
        """The revive threads started (ended ones until the next starts); ``on_disable`` waits for them."""
        self._revive_stop = threading.Event()
        self.lines = Lines(
            lambda: self.system().output_backend(),
            lambda: self.system().input_backend(),
            grace_s=lambda: self.grace_s(),
            on_changed=self._line_changed,
        )
        """The open Lines, one per device and direction, shared by every node using the device."""

    def on_disable(self) -> None:
        """Stop the watch and every revive, and close every Line; returns once their threads ended.

        Each thread is waited for up to 2 s (``REVIVE_STOP_WAIT_S`` for a revive).
        """
        self._revive_stop.set()
        with self._lock:
            self._disabled = True  # under the lock: no revive thread starts after this
            wakes = list(self._revive_wakes.values())
            revives = list(self._revive_threads)
        for wake in wakes:
            wake.set()  # a revive waiting to try again ends
        self._stop_watch()
        self.lines.close_all()
        # Outside the lock: a revive thread takes it on its way out.
        for thread in revives:
            if thread is not threading.current_thread():
                thread.join(timeout=REVIVE_STOP_WAIT_S)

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

        System default, built in, takes only its Minimum latency: saved with ``replaces`` System
        default, no sides and its own name.

        Raises:
            Refusal: The name is empty, taken or ``System default``, the device names neither an
                input nor an output, its Minimum latency is out of range, System default is renamed
                or given a side, or the list cannot be read.
        """
        name = device.name
        if device.buffer_ms is not None and not 0 <= device.buffer_ms <= MAX_BUFFER_MS:
            raise Refusal(f"The Minimum latency is from 0 to {MAX_BUFFER_MS} ms.")
        if replaces == DEFAULT_DEVICE:
            if not device.built_in or device.input is not None or device.output is not None:
                raise Refusal(f"'{DEFAULT_DEVICE}' is built in: only its Minimum latency can change.")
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
        return _line_health(self.lines.get(kind, entry.name), kind, text, self._revive_of(kind, entry.name))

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
        name = listing.default.name
        return _line_health(self.lines.get(kind, name), kind, text, self._revive_of(kind, name))

    def _revive_of(self, kind: Kind, device: str) -> Revive | None:
        with self._lock:
            return self._revives.get((kind, device))

    # -- revive ---------------------------------------------------------------------------

    def revive(self, name: str, kind: Kind) -> None:
        """Revive the ``kind`` side of the device ``name`` (``System default`` included) now.

        Returns at once; the revive runs on a thread of its own, and health follows it.

        Raises:
            Refusal: The device is not in use (no open Line), or it delivers or takes audio.
        """
        entry = self.entry_for(name, kind)
        line = self.lines.get(kind, entry.name) if entry is not None else None
        if line is None or line.paused:
            raise Refusal(f"Device '{name}' is not in use: only a device in use can be revived.")
        if not line.silent:
            what = "delivers" if kind == "input" else "takes"
            raise Refusal(f"Device '{name}' {what} audio: no revive needed.")
        with self._lock:
            self._revive_tried.add(line.key)
        self._start_revive(line)

    def _follow_revive(self, line: Line) -> None:
        """Start the revive of a Line that went silent or opened silent; the revive tries again itself."""
        key = line.key
        start = False
        with self._lock:
            revive = self._revives.get(key)
            if line.closed:
                if revive is None or not revive.reviving:  # not the revive's own reopening
                    self._revive_tried.discard(key)
                    self._revives.pop(key, None)
            elif line.paused:
                pass
            elif line.silent:
                if key not in self._revive_tried and not self._disabled:
                    self._revive_tried.add(key)
                    start = True
            elif line.cycled:  # it works: the next silence is revived again
                self._revive_tried.discard(key)
                if revive is not None and not revive.reviving:
                    self._revives.pop(key)
        if start:
            self._start_revive(line)

    def _start_revive(self, line: Line) -> None:
        with self._lock:
            revive = self._revives.get(line.key)
            if self._disabled or (revive is not None and revive.reviving):
                return
            wake = self._revive_wakes.get(line.key)
            if wake is not None:  # waiting to try again: now
                wake.set()
                return
            wake = self._revive_wakes[line.key] = threading.Event()
            self._revives[line.key] = Revive()
            thread = threading.Thread(
                target=self._revive_until_running, args=(line, wake), name=REVIVE_THREAD, daemon=True
            )
            # Started under the lock, as on_disable collects the threads to wait for under it.
            self._revive_threads = {t for t in self._revive_threads if t.is_alive()} | {thread}
            thread.start()
        self._schedule_changed()

    def _revive_until_running(self, line: Line, wake: threading.Event) -> None:
        """Revive ``line``'s device, and try again while its Line stays silent; on the revive's thread.

        Between tries it waits ``REVIVE_RETRY_S``, doubled after each failure up to
        ``REVIVE_RETRY_MAX_S``; ``wake`` set (a request) ends the wait at once.
        """
        key = line.key
        retry_s = REVIVE_RETRY_S
        current: Line | None = line
        try:
            while current is not None:
                failure = self._revive(current)
                with self._lock:
                    current = None if failure is None else self._still_silent(key)
                    if current is None:
                        # Revived, or nothing left to revive (its users left, it works, it paused):
                        # its next silence starts a revive afresh.
                        self._revives.pop(key, None)
                        self._revive_tried.discard(key)
                        return
                    self._revives[key] = Revive(failure)
                    wake.clear()
                self._schedule_changed()
                logger.info("Reviving %s is tried again in %g s", current.what, retry_s)
                wake.wait(retry_s)
                retry_s = min(retry_s * 2, REVIVE_RETRY_MAX_S)
                with self._lock:
                    current = self._still_silent(key)
                    if current is None:
                        self._revives.pop(key, None)
                        self._revive_tried.discard(key)
                        return
                    self._revives[key] = Revive()
                self._schedule_changed()
        finally:
            with self._lock:
                if self._revive_wakes.get(key) is wake:
                    del self._revive_wakes[key]
            self._schedule_changed()

    def _still_silent(self, key: LineKey) -> Line | None:
        """The open Line of ``key`` a revive should try again: silent, or never run; else ``None``.

        A Line opened again by the revive (under PortAudio) that has not delivered yet counts, though
        it is not ``silent`` until ``NO_AUDIO_SECONDS`` passed. Called with the lock held.
        """
        if self._disabled or self._revive_stop.is_set():
            return None
        line = self.lines.get(*key)
        if line is None or line.paused or (line.cycled and not line.silent):
            return None
        return line

    def _revive(self, line: Line) -> str | None:
        """Revive ``line``'s device once, then wait for it to run; return why it failed, or ``None``."""
        kind, device = line.key
        failure: str | None = None
        try:
            system = self.system()
            if not system.revive(kind, str(device)):
                # The sound system can only open the stream again: close the Line, read the devices
                # again while no other Line is open (never on Linux), and let its users open it.
                line.failure = "it is opened again to revive it"
                self.lines.reopen(line, lambda: self._read_again_for_revive(system))
            if self._wait_running(line.key) is False:
                failure = f"it still {'delivers' if kind == 'input' else 'takes'} no audio"
        except Refusal as exc:
            failure = exc.message
        except Exception as exc:
            # Boundary: the sound system. The revive failed; health says why.
            logger.exception("reviving %s failed", line.what)
            failure = str(exc) or type(exc).__name__
        if failure is not None:
            logger.info("Reviving %s failed: %s", line.what, failure)
        return failure

    def _read_again_for_revive(self, system: SoundSystem) -> None:
        if self.reads_again and self.lines.when_idle(lambda: system.refresh(idle=True)):
            with self._lock:
                self.stale = False
            self._check(system)

    def _wait_running(self, key: LineKey) -> bool | None:
        """Wait for the device's Line to run; ``None`` if none is open (its users left meanwhile)."""
        deadline = time.monotonic() + REVIVE_WAIT_S
        while True:
            line = self.lines.get(*key)
            if line is not None and line.cycled and not line.silent and not line.paused:
                return True
            if time.monotonic() >= deadline or self._revive_stop.wait(REVIVE_POLL_S):
                return None if line is None or line.paused else False

    # -- monitoring (the Audio Devices editor) ----------------------------------------------

    def line_of(self, name: str, kind: Kind) -> Line | None:
        """The open Line of the ``kind`` side of the device ``name`` (System default included); ``None``."""
        entry = self.entry_for(name, kind)
        return self.lines.get(kind, entry.name) if entry is not None else None

    def listen(self, name: str, user: InputUser) -> InputLine:
        """Open the input of the device ``name`` for ``user``, as a node would; blocks while it opens.

        The editor's *Listen*: the meters then show a device no graph uses. ``line.remove_user(user)``
        ends it; the grace period starts if it was the last user.

        Raises:
            Refusal: The device does not open, is not plugged in or not added (``resolve`` says why).
        """
        return self.lines.take_input(self.resolve(name, "input"), user)

    def play_test_tone(self, name: str, tone: ToneUser) -> None:
        """Play ``tone`` once on the output of the device ``name``; blocks until it has played.

        The tone is one more user of the device's Line: it sums with whatever else plays there. Its
        user leaves once the tone and what the device still holds have played, after
        ``TONE_WAIT_S`` at the latest.

        Raises:
            Refusal: The device does not open, is not plugged in or not added.
        """
        line = self.lines.take_output(self.resolve(name, "output"), tone, self.device_buffer_s(name))
        try:
            tone.play(line)
            deadline = time.monotonic() + TONE_WAIT_S
            while not tone.done and not line.closed and time.monotonic() < deadline:
                time.sleep(REVIVE_POLL_S)
            if tone.done and not line.closed:
                # What the device still holds plays out before the tone's user leaves.
                time.sleep(min(TONE_WAIT_S, line.device_latency))
        finally:
            tone.stop(line)
            line.remove_user(tone)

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
        """The Minimum latency of the saved output ``name``, in seconds; ``None`` for as little as it allows.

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

    def users(self) -> list[object]:
        """Return every user ``note_use`` holds now (the badges of the Device In and Device Out nodes)."""
        with self._lock:
            return list(self._used.keys())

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

    def _line_changed(self, line: Line) -> None:
        """A Line opened, closed, first ran, went silent or works again: revive it, and ``_changed``.

        A silent Line is revived (``_follow_revive``); ``_changed`` runs on the event loop if one
        runs. Called on the thread of whoever took the Line, the Line's own or its grace timer, without a
        lock held; the listeners draw node badges, which the event loop does.
        """
        self._follow_revive(line)
        self._schedule_changed()

    def _schedule_changed(self) -> None:
        """``_changed`` on the event loop if one runs; any thread may call it."""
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


def _line_health(line: Line | None, kind: Kind, text: str, revive: Revive | None = None) -> DeviceHealth:
    """The health of a listed device whose ``kind`` Line is ``line``; ``text`` says what it delivers.

    A Line paused for its grace period neither plays nor records: the device is ``closed`` to its
    nodes, though its stream stays open. ``revive`` is the device's revive, under way or failed.
    """
    if revive is not None and revive.reviving:
        return DeviceHealth("silent", f"{text}: silent, reviving", reviving=True)
    if line is None or line.paused:
        return DeviceHealth("closed", text)
    if line.silent:
        what = "delivers" if kind == "input" else "takes"
        if revive is not None:
            return DeviceHealth(
                "silent", f"{text}: silent, revive failed: {revive.failure}. {silence_advice(kind)}"
            )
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
