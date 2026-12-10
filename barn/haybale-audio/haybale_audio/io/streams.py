"""What a sound system offers: device streams, and the devices to choose from.

``DeviceInput`` and ``DeviceOutput`` (``haybale_audio.io.device``) work on these protocols only;
``haybale_audio.io.sound_system`` chooses the sound system that implements them on this computer.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

import numpy as np

from haybale_audio.io.devices import DeviceEntry, Kind
from haybale_audio.io.rings import RingCounts

#: Called with each block, on the stream's reader thread, or on JACK's thread: (frames, channels)
#: float32, whether the device reported lost input, and the frames lost just before this block,
#: counted by the C callback (0 when the sound system cannot tell).
InputCallback = Callable[[np.ndarray, bool, int], None]


class OutputRing(Protocol):
    """One user's ring on an output stream: the user writes into it, the stream plays it in the sum.

    ``write`` runs on the user's thread, ``counts`` on the Line's watch; neither waits on the device.
    """

    @property
    def capacity(self) -> int:
        """Frames the ring holds at most."""
        ...

    def write(self, data: np.ndarray) -> int:
        """Queue ``data`` (frames, channels) float32; return the frames queued, fewer if the ring is full."""
        ...

    def counts(self) -> RingCounts:
        """Return what the ring counted (``RingCounts``); ``ran_dry`` starts again."""
        ...


class OutputStream(Protocol):
    """A device's output: it plays the sum of the rings it was given (``play``), and nothing else.

    A stream stopped and started again plays nothing of before.
    """

    def start(self) -> None: ...
    def stop(self) -> None: ...
    def close(self) -> None: ...

    @property
    def latency(self) -> float:
        """Seconds from the rings to the device's output, as the device reports them."""
        ...

    @property
    def holds_buffer(self) -> bool:
        """Whether the stream holds the Minimum latency itself, beyond the rings.

        PortAudio's blocking fallback does; its users' rings then hold only the Prefill.
        """
        ...

    @property
    def delivered(self) -> int:
        """Frames the device asked for since the stream opened: grows while the device plays."""
        ...

    @property
    def period_frames(self) -> int:
        """Frames of the device's last period; 0 before the first."""
        ...

    @property
    def failure(self) -> str | None:
        """Why the sound system ended the stream, once it has; ``None`` while it plays."""
        ...

    def ring(self, frames: int) -> OutputRing:
        """Return a new ring of ``frames`` frames of the stream's channels; it plays once ``play``-ed.

        Raises:
            MemoryError: The ring cannot be made.
        """
        ...

    def play(self, ring: OutputRing) -> None:
        """Add ``ring`` to the sum from the next period on; its first short period is no dropout.

        Raises:
            RuntimeError: The stream plays as many rings as it can.
        """
        ...

    def pause(self, ring: OutputRing) -> None:
        """Take ``ring`` out of the sum and empty it; it plays again after ``play``."""
        ...

    def drop(self, ring: OutputRing) -> None:
        """Take ``ring`` out of the sum, for good: its user is done with it."""
        ...


class OutputBackend(Protocol):
    def device_info(self, device: str | int | None) -> tuple[int, int]:
        """Return the device's default sample rate and its output channel count."""
        ...

    def open(
        self, device: str | int | None, sample_rate: int, channels: int, latency: float | None = None
    ) -> OutputStream:
        """Open a stream; ``latency`` is the Minimum latency in seconds, ``None`` as little as it allows.

        Only a stream that ``holds_buffer`` uses ``latency``; the others play their rings at the
        device's least latency.
        """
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

        ``None`` where no C callback counts: a block reaching Python is the only sign of input.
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

    def output_backend(self) -> OutputBackend: ...

    def input_backend(self) -> InputBackend: ...
