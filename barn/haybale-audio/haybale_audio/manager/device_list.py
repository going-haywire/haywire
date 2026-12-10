"""This machine's audio device list, ``~/.haywire/audio-devices.toml``.

A device is a sound card or interface under a name the user chose, mapped to what this machine's
sound system calls its input and its output (``DeviceEntry.name``). Graphs name the device; every
project on the machine shares the list, so a graph opened on another machine finds its devices
under the same names once they are added there::

    [devices."Desk mic"]
    input = "HyperX Virtual Surround Sound Analog Stereo"

    [devices.Speakers]
    output = "Built-in Audio Analog Stereo"
    buffer_ms = 200

``buffer_ms`` is the output's Minimum latency: the least latency heard from each Device Out on it,
the device's own included, which holds of the program raise (``DeviceOutput``);
``DEFAULT_BUFFER_MS`` when it is left out, 0 for as little as the device allows. The key keeps its
name from when it was the Device Buffer.

System default is a device too, built in: each side is whichever device the sound system
chooses now, and it is never removed. Its table holds only a ``buffer_ms``, and is written only
once that differs from ``DEFAULT_BUFFER_MS``::

    [devices."System default"]
    buffer_ms = 150
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from haybale_audio.io.device import DEFAULT_DEVICE
from haybale_audio.io.devices import Kind
from haywire.api import read_toml, to_builtin, write_toml

#: The Minimum latency of an output that names none, and of System default, in milliseconds.
DEFAULT_BUFFER_MS = 50
#: The longest Minimum latency, in milliseconds.
MAX_BUFFER_MS = 1000


class DeviceListError(ValueError):
    """The device list cannot be read; the message names the file and, where known, the device."""


@dataclass(frozen=True)
class AudioDevice:
    """A sound device under the user's name for it.

    Attributes:
        name: The name graphs and the device menus use.
        input: The sound system's name of its input, ``None`` for a device without one here.
        output: The sound system's name of its output, ``None`` for a device without one here.
        buffer_ms: The output's Minimum latency in milliseconds, 0 for as little as the device allows;
            ``None`` for ``DEFAULT_BUFFER_MS``.
    """

    name: str
    input: str | None = None
    output: str | None = None
    buffer_ms: int | None = None

    @property
    def built_in(self) -> bool:
        """Whether this is System default: both sides the sound system's choice, never removed."""
        return self.name == DEFAULT_DEVICE

    def system_name(self, kind: Kind) -> str | None:
        """Return the sound system's name of the device's ``kind`` side; ``None`` if it has none.

        ``None`` for System default too, whose sides name no device: the sound system chooses.
        """
        return self.input if kind == "input" else self.output


def device_list_path() -> Path:
    """Return where this machine's device list lives (read at call time, so HOME may change)."""
    return Path.home() / ".haywire" / "audio-devices.toml"


def load_devices(path: Path) -> dict[str, AudioDevice]:
    """Read every device in ``path``, by name, System default first; a missing file has System default alone.

    Raises:
        DeviceListError: The file is not valid TOML, or a device is malformed.
    """
    devices: dict[str, AudioDevice] = {DEFAULT_DEVICE: AudioDevice(DEFAULT_DEVICE)}
    if not path.is_file():
        return devices
    try:
        data = to_builtin(read_toml(path))
    except (ValueError, OSError) as exc:  # read_toml raises toml.TomlDecodeError, a ValueError
        raise DeviceListError(f"{path}: {exc}") from exc
    tables = data.get("devices", {})
    if not isinstance(tables, dict):
        raise DeviceListError(f"{path}: [devices] must be a table")
    for name, table in tables.items():
        if not isinstance(table, dict):
            raise DeviceListError(f"{path}: device '{name}' must be a table")
        sides = {kind: table.get(kind) for kind in ("input", "output")}
        if name == DEFAULT_DEVICE:
            if sides["input"] is not None or sides["output"] is not None:
                raise DeviceListError(
                    f"{path}: '{DEFAULT_DEVICE}' is built in: the sound system chooses its devices, "
                    "so it holds only a buffer_ms"
                )
        else:
            for kind, value in sides.items():
                if value is not None and (not isinstance(value, str) or not value):
                    raise DeviceListError(f"{path}: device '{name}': {kind} must be a device name")
            if sides["input"] is None and sides["output"] is None:
                raise DeviceListError(f"{path}: device '{name}' needs an input or an output")
        buffer_ms = table.get("buffer_ms")
        if buffer_ms is not None and (
            isinstance(buffer_ms, bool)
            or not isinstance(buffer_ms, int)
            or not 0 <= buffer_ms <= MAX_BUFFER_MS
        ):
            raise DeviceListError(
                f"{path}: device '{name}': buffer_ms must be a whole number of milliseconds, "
                f"from 0 to {MAX_BUFFER_MS}"
            )
        devices[name] = AudioDevice(name, sides["input"], sides["output"], buffer_ms)
    return devices


def save_devices(path: Path, devices: Iterable[AudioDevice]) -> None:
    """Write ``devices`` to ``path`` as the whole device list, keeping the file's comments."""
    document = read_toml(path) if path.is_file() else {}
    if "devices" not in document:
        document["devices"] = {}
    tables = document["devices"]
    # System default is written only while it differs from its built-in self.
    wanted = {d.name: d for d in devices if not (d.built_in and d.buffer_ms is None)}
    for name in [name for name in tables if name not in wanted]:
        del tables[name]
    for name, device in wanted.items():
        if name not in tables:
            tables[name] = {}
        for kind in ("input", "output"):
            value = device.system_name(kind)
            if value is None:
                tables[name].pop(kind, None)
            else:
                tables[name][kind] = value
        if device.buffer_ms is None:
            tables[name].pop("buffer_ms", None)
        else:
            tables[name]["buffer_ms"] = device.buffer_ms
    path.parent.mkdir(parents=True, exist_ok=True)
    write_toml(path, document)
