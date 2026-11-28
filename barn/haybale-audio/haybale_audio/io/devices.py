"""Which sound devices the device menus offer, and what each one delivers.

PortAudio lists every entry of every host API. Some of them don't work, or break other programs'
sound, on the system they run on: on Linux with a sound server, the ALSA cards (``hw:``), which
the server holds, and ALSA's plugins, which are the server's default device again; on Windows,
the same device once per host API. ``catalogue`` keeps the entries that work and works out what
each one delivers, from what PortAudio reports.
"""

from __future__ import annotations

import logging
import os
import sys
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

logger = logging.getLogger(__name__)

Kind = Literal["input", "output"]
#: The sound server that holds the cards on Linux, if one runs.
SoundServer = Literal["pipewire", "pulseaudio"] | None

ALSA = "ALSA"
JACK = "JACK Audio Connection Kit"
PULSEAUDIO = "PulseAudio"
WASAPI = "Windows WASAPI"
ASIO = "ASIO"
#: Host APIs whose entries go through the Linux sound server.
_SERVER_HOST_APIS = (JACK, PULSEAUDIO)
#: Host APIs offered on Windows when WASAPI is there: MME, DirectSound and WDM-KS list the same
#: devices again, MME with names cut to 31 characters.
_WINDOWS_HOST_APIS = (WASAPI, ASIO)
#: Channels an ALSA plugin reports when it takes any count: a limit, not channels anything feeds.
_OPEN_ENDED_CHANNELS = 32
#: Channels recorded from an open-ended entry: the server's default device is stereo.
_OPEN_ENDED_RECORDS = 2


@dataclass(frozen=True)
class DeviceEntry:
    """One entry of the sound system's device list, seen from one direction.

    Attributes:
        index: PortAudio's device index.
        name: The entry's name, as saved in a Device setting.
        host_api: The name of the host API the entry belongs to.
        channels: Channels the entry delivers in this direction; ``reported`` less a sound server's
            output monitor, and 2 for an ALSA plugin that takes any count.
        reported: Channels PortAudio reports in this direction.
        sample_rate: The entry's default sample rate.
        open_ended: An ALSA plugin that takes any channel count, such as PipeWire's ``default``.
        offered: Whether the device menus list the entry.
    """

    index: int
    name: str
    host_api: str
    channels: int
    reported: int
    sample_rate: int
    open_ended: bool
    offered: bool


def catalogue(
    kind: Kind,
    devices: Iterable[Mapping[str, Any]],
    host_apis: Sequence[Mapping[str, Any]],
    platform: str,
    server: SoundServer,
) -> list[DeviceEntry]:
    """Return every ``kind`` entry of ``devices``, with what it delivers and whether it is offered.

    Args:
        kind: The direction.
        devices: ``sounddevice.query_devices()``.
        host_apis: ``sounddevice.query_hostapis()``.
        platform: ``sys.platform``.
        server: The Linux sound server that runs (``sound_server()``), ``None`` for none.
    """
    api_names = [str(api["name"]) for api in host_apis]
    windows_apis = platform == "win32" and WASAPI in api_names
    entries = []
    for index, device in enumerate(devices):
        reported = int(device[f"max_{kind}_channels"])
        if reported <= 0:
            continue
        name = str(device["name"])
        api = api_names[int(device["hostapi"])] if int(device["hostapi"]) < len(api_names) else ""
        open_ended = api == ALSA and "(hw:" not in name and reported >= _OPEN_ENDED_CHANNELS
        channels = reported
        if kind == "input":
            if api == JACK and server == "pipewire":
                channels = _pipewire_capture_channels(reported, int(device["max_output_channels"]))
            elif open_ended:
                channels = _OPEN_ENDED_RECORDS
        if platform.startswith("linux") and server is not None:
            offered = api in _SERVER_HOST_APIS and not (kind == "input" and name.startswith("Monitor of "))
        elif windows_apis:
            offered = api in _WINDOWS_HOST_APIS
        else:
            offered = True
        entries.append(
            DeviceEntry(
                index=index,
                name=name,
                host_api=api,
                channels=channels,
                reported=reported,
                sample_rate=int(device["default_samplerate"]),
                open_ended=open_ended,
                offered=offered and channels > 0,
            )
        )
    return entries


def _pipewire_capture_channels(inputs: int, outputs: int) -> int:
    """Return the capture channels of a PipeWire JACK entry with ``inputs`` and ``outputs``.

    PipeWire's JACK layer makes one client per card holding its source and its sink; the client's
    inputs are the source's capture channels followed by the sink's monitor, one channel per output,
    and PortAudio records the first ones. A client with no more inputs than outputs is a sink, or a
    program's stream, whose inputs are all monitor.
    """
    if outputs <= 0:
        return inputs
    return max(0, inputs - outputs)


def default_index(kind: Kind, host_apis: Sequence[Mapping[str, Any]], platform: str) -> int | None:
    """Return the device the System default entry opens; ``None`` for PortAudio's own default.

    On Windows PortAudio's default is MME's, which the menus do not offer: the default is WASAPI's.
    """
    if platform != "win32":
        return None
    for api in host_apis:
        if api["name"] == WASAPI and int(api[f"default_{kind}_device"]) >= 0:
            return int(api[f"default_{kind}_device"])
    return None


def sound_server() -> SoundServer:
    """Return the Linux sound server that runs, found by its socket; ``None`` elsewhere."""
    if not sys.platform.startswith("linux"):
        return None
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if not runtime:
        return None
    if (Path(runtime) / "pipewire-0").exists():
        return "pipewire"
    if (Path(runtime) / "pulse" / "native").exists():
        return "pulseaudio"
    return None


def label(entry: DeviceEntry, kind: Kind, platform: str) -> str:
    """Return the text the menu shows for ``entry``: its name, what it delivers, and its rate."""
    parts = (
        []
        if entry.open_ended and kind == "output"
        else [f"{entry.channels} {'in' if kind == 'input' else 'out'}"]
    )
    parts.append(f"{entry.sample_rate / 1000:g} kHz")
    if platform == "win32":
        parts.append(entry.host_api.removeprefix("Windows "))
    return f"{entry.name} — {' · '.join(parts)}"


def current_entries(kind: Kind) -> tuple[list[DeviceEntry], DeviceEntry | None]:
    """Return the ``kind`` entries of the sound system and the entry System default opens.

    Both are empty when no sound system is available.
    """
    try:
        import sounddevice as sd

        host_apis = list(sd.query_hostapis())
        devices = list(sd.query_devices())
        index = default_index(kind, host_apis, sys.platform)
        if index is None:
            index = int(sd.default.device[0 if kind == "input" else 1])
            if index < 0:
                index = int(sd.query_devices(kind=kind)["index"])
    except Exception:
        # Optional feature: without PortAudio the list is empty and the default device is used.
        logger.debug("no %s devices listed", kind, exc_info=True)
        return [], None
    entries = catalogue(kind, devices, host_apis, sys.platform, sound_server())
    default = next((entry for entry in entries if entry.index == index), None)
    return entries, default


def find(name: str, entries: list[DeviceEntry]) -> DeviceEntry | None:
    """Return the entry named ``name``, an offered one before one that is not; ``None`` if none is."""
    named = [entry for entry in entries if entry.name == name]
    return next((entry for entry in named if entry.offered), named[0] if named else None)
