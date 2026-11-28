"""The entries of the device menus, whichever sound system lists them.

A ``DeviceEntry`` is one device as the menus offer it, with what it delivers; ``label`` is the
text the menu shows for it. The sound systems that make the entries are
``haybale_audio.io.portaudio_system`` and ``haybale_audio.io.jack_system``.
"""

from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

Kind = Literal["input", "output"]
#: The sound server that holds the cards on Linux, if one runs.
SoundServer = Literal["pipewire", "pulseaudio"] | None
#: A number at the end of a name, as a sound system appends one to a device it lists twice.
_TRAILING_NUMBER = re.compile(r"\s+\d+$")


@dataclass(frozen=True)
class DeviceEntry:
    """One entry of the sound system's device list, seen from one direction.

    Attributes:
        index: The sound system's index of the entry: PortAudio's device index, or its place in
            JACK's list.
        name: The entry's name, as saved in a Device setting.
        host_api: The name of the host API the entry belongs to.
        channels: Channels the entry delivers in this direction; ``reported`` less a sound server's
            output monitor, and 2 for an ALSA plugin that takes any count.
        reported: Channels the sound system reports in this direction.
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


def find(name: str, entries: list[DeviceEntry]) -> DeviceEntry | None:
    """Return the entry named ``name``, an offered one before one that is not; ``None`` if none is."""
    named = [entry for entry in entries if entry.name == name]
    return next((entry for entry in named if entry.offered), named[0] if named else None)


def match(name: str, entries: list[DeviceEntry]) -> DeviceEntry | None:
    """Return the offered entry that the device saved as ``name`` is now; ``None`` if none is.

    The entry named ``name`` first; else the one entry whose name is ``name`` once a number at the
    end of either is left out (``Headset 2`` for ``Headset``). Two such entries match neither.
    """
    offered = [entry for entry in entries if entry.offered]
    exact = next((entry for entry in offered if entry.name == name), None)
    if exact is not None:
        return exact
    base = _TRAILING_NUMBER.sub("", name)
    alike = [entry for entry in offered if _TRAILING_NUMBER.sub("", entry.name) == base]
    return alike[0] if len(alike) == 1 else None
