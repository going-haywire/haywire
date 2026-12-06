"""What a sound system offers: device streams, and the devices to choose from.

``DeviceInput`` and ``DeviceOutput`` (``haybale_audio.io.device``) work on these protocols only;
``haybale_audio.io.sound_system`` chooses the sound system that implements them on this computer.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

import numpy as np

from haybale_audio.io.devices import DeviceEntry, Kind

#: Called with each block, on the device's thread or, where the callback is C's, on the stream's
#: reader thread: (frames, channels) float32, whether the device reported lost input, and the
#: frames lost just before this block, counted by the sound system from its own clock and by the
#: C callback's ring (0 when it cannot tell).
InputCallback = Callable[[np.ndarray, bool, int], None]


class OutputStream(Protocol):
    def start(self) -> None: ...
    def stop(self) -> None: ...
    def close(self) -> None: ...

    @property
    def buffer_frames(self) -> int:
        """Frames the device holds ahead of playback when its buffer is full."""
        ...

    @property
    def write_available(self) -> int:
        """Frames the device can take without blocking."""
        ...

    @property
    def failure(self) -> str | None:
        """Why the sound system ended the stream, once it has; ``None`` while it plays."""
        ...

    @property
    def delivered(self) -> int | None:
        """Frames the device took since the stream opened, counted by a C callback.

        ``None`` where the device is fed by Python's callback or by a blocking stream.
        """
        ...

    def write(self, data: np.ndarray) -> bool:
        """Block until the device has room for ``data`` (frames, channels); return ``True`` if it ran dry."""
        ...


class OutputBackend(Protocol):
    def device_info(self, device: str | int | None) -> tuple[int, int]:
        """Return the device's default sample rate and its output channel count."""
        ...

    def open(
        self, device: str | int | None, sample_rate: int, channels: int, latency: float | None = None
    ) -> OutputStream:
        """Open a stream; ``latency`` is the device buffer in seconds, ``None`` for the device's default."""
        ...


class InputStream(Protocol):
    def start(self) -> None: ...
    def stop(self) -> None: ...
    def close(self) -> None: ...

    @property
    def latency(self) -> float:
        """Seconds from the device's input to the callback, as the device reports them."""
        ...

    @property
    def delivered(self) -> int | None:
        """Frames the device delivered since the stream opened, counted by a C callback.

        ``None`` where the callback is Python's: a block reaching Python is the only sign of input.
        """
        ...

    @property
    def failure(self) -> str | None:
        """Why the sound system ended the stream, once it has; ``None`` while it records."""
        ...


class InputBackend(Protocol):
    def device_info(self, device: str | int | None) -> tuple[int, int]:
        """Return the device's default sample rate and its input channel count."""
        ...

    def open(
        self,
        device: str | int | None,
        sample_rate: int,
        channels: int,
        block_size: int,
        callback: InputCallback,
    ) -> InputStream:
        """Open a stream that calls ``callback`` with each block of ``block_size`` frames it records."""
        ...


class DeviceWatch(Protocol):
    """A sound system's own report of devices coming and going, while it is ``alive``."""

    @property
    def alive(self) -> bool:
        """Whether the watch still reports: ``False`` once the sound server stopped."""
        ...

    def close(self) -> None: ...


class SoundSystem(Protocol):
    """One way of reaching this computer's sound devices: the device menus and the streams."""

    def entries(self, kind: Kind) -> tuple[list[DeviceEntry], DeviceEntry | None]:
        """Return the ``kind`` entries and the one System default opens; both empty without devices."""
        ...

    def refresh(self, *, idle: bool = False) -> bool:
        """Read the devices again; return whether ``entries`` now lists them as they are.

        ``idle``: the caller knows no stream of the process is open (no Line is), so the sound
        system need not look before it restarts.
        """
        ...

    def watch(self, on_change: Callable[[], None]) -> DeviceWatch | None:
        """Call ``on_change`` whenever a device may have come or gone; ``None`` if the system cannot.

        ``on_change`` runs on a thread of the sound system's own and must only take note: it may
        not call back into the sound system.
        """
        ...

    def revive(self, kind: Kind, device: str) -> bool:
        """Revive the ``kind`` device ``device`` (as ``entries`` names it), open but silent.

        Returns ``True`` once revived in place: its open stream should run again. ``False`` when
        this sound system can only open the stream again, which the caller does.

        Raises:
            Refusal: Why it could not revive the device.
        """
        ...

    def output_backend(self, *, python_callbacks: bool = False) -> OutputBackend:
        """Return the output backend; ``python_callbacks`` keeps the Python path where C's would run."""
        ...

    def input_backend(self, *, python_callbacks: bool = False) -> InputBackend:
        """Return the input backend; ``python_callbacks`` keeps the Python callbacks where C's would run."""
        ...
