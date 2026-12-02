"""What a Device In or Device Out node asks the manager: its Device menu, the device it opens and its Line.

A node saves System default or the name of a device added in Audio devices. A graph saved before
devices were added names the device as this machine's sound system calls it; such a name still
opens that device (``AudioDevicesState.resolve``). Outside an app (a node made by a test or the
docs) there is no ``AudioDevicesState``: the menu lists the sound system's devices, and each node
opens a Line of its own.
"""

from __future__ import annotations

from haybale_audio.io.device import (
    DEFAULT_DEVICE,
    device_options,
    input_channel_count,
    refreshed_device_options,
)
from haybale_audio.io.devices import Kind
from haybale_audio.io.lines import Lines
from haybale_audio.manager.badge import audio_devices_state
from haybale_audio.manager.device_list import DEFAULT_BUFFER_MS


def device_menu(kind: Kind, current: str | None = None) -> dict[str, str]:
    """The Device menu of a ``kind`` node whose setting is ``current``: the value saved, and its text."""
    state = audio_devices_state()
    if state is None:
        return device_options(kind, current)
    return state.menu(kind, current)


def refreshed_device_menu(kind: Kind, current: str | None = None) -> dict[str, str]:
    """Read the devices again (the menu's refresh button), then return ``device_menu``."""
    state = audio_devices_state()
    if state is None:
        return refreshed_device_options(kind, current)
    state.refresh()
    return state.menu(kind, current)


def device_lines() -> Lines | None:
    """The app's Lines, shared by every node; ``None`` outside an app (each node opens its own)."""
    state = audio_devices_state()
    return state.lines if state is not None else None


def device_buffer(saved: str) -> float | None:
    """The Device Buffer of the output the saved Device setting names, in seconds; ``None``: the device's."""
    state = audio_devices_state()
    if state is None:
        return DEFAULT_BUFFER_MS / 1000
    return state.device_buffer_s(saved.strip())


def device_to_open(kind: Kind, saved: str) -> str | int | None:
    """The device a ``kind`` stream of the saved Device setting opens now: a name, an index or the default.

    Raises:
        DeviceAbsent: The device is not plugged in now (``AudioDevicesState.resolve``).
        Refusal: The device is not added on this machine, or has no ``kind`` side.
    """
    text = saved.strip()
    state = audio_devices_state()
    if state is not None:
        return state.resolve(text, kind)
    if not text or text == DEFAULT_DEVICE:
        return None
    return int(text) if text.isdigit() else text


def input_channels(saved: str | None) -> int:
    """The channels the input the saved Device setting names delivers now; 0 if unknown."""
    state = audio_devices_state()
    if state is None:
        return input_channel_count(saved)
    entry = state.entry_for(saved, "input")
    if entry is None:
        return 0
    return entry.channels if entry.channels > 0 else entry.reported
