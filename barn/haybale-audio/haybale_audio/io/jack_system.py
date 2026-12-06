"""Sound devices through JACK: PipeWire's JACK layer (pipewire-jack) on Linux, or a JACK server.

Each stream is a JACK client of its own, made when the stream opens and closed when it stops, and
linked to the device's ports by name. JACK lists the ports as they are, so a device plugged in
later is listed without a refresh, and nothing here waits for the server's cycle: a device that
runs no cycle only delivers no audio, which ``DeviceInput`` and ``DeviceOutput`` report. Every
stream runs at the server's sample rate.

A JACK client is one per program or one per card: PipeWire makes one per card holding its
microphone (``capture_*`` ports) and its speakers (``playback_*``), with ``monitor_*`` ports
carrying what the speakers play. An entry is a client; its input channels are its ports one
reads, less the monitor, and its output channels the ports one writes.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from typing import Any

import numpy as np

from haybale_audio.io import pipewire_config, pulse
from haybale_audio.io.devices import DeviceEntry, Kind
from haybale_audio.io.streams import InputCallback, InputStream, OutputStream
from haywire.api import Refusal

logger = logging.getLogger(__name__)

HOST_API = "JACK"
#: The start of the names of the JACK clients this library makes; the menus leave them out.
CLIENT_PREFIX = "Haywire"
#: The start of the names of a sink's ports carrying what it plays, not what a microphone hears.
_MONITOR = "monitor_"
#: Device periods the output holds ahead when the Device Buffer asks for less.
_MIN_PERIODS = 2
#: Frames of the longest period PipeWire runs: the output's ring has room for it besides its fill.
_MAX_PERIOD = 8192
#: Bytes of a float32 sample.
_SAMPLE_BYTES = 4


def _jack() -> Any:
    import jack  # optional: JACK-Client needs libjack, which PipeWire's pipewire-jack provides

    # Before the first client: PipeWire must never cancel a client's thread inside Python.
    pipewire_config.use_own_config()
    return jack


def connect(name: str) -> Any | None:
    """Return a new client of the JACK server, named ``name``; ``None`` when no server answers."""
    try:
        jack = _jack()
    except (ImportError, OSError):  # OSError: JACK-Client is there, libjack is not
        logger.debug("no JACK library", exc_info=True)
        return None
    try:
        return jack.Client(name, no_start_server=True)
    except jack.JackOpenError:
        logger.debug("no JACK server", exc_info=True)
        return None


def server_answers() -> bool:
    """Whether a JACK server answers: PipeWire's JACK layer, or a JACK server."""
    client = connect(f"{CLIENT_PREFIX} probe")
    if client is None:
        return False
    client.close()
    return True


class JackSystem:
    """The devices as JACK lists them now: no refresh is needed."""

    def entries(self, kind: Kind) -> tuple[list[DeviceEntry], DeviceEntry | None]:
        client = connect(f"{CLIENT_PREFIX} devices")
        if client is None:
            return [], None
        try:
            return catalogue(kind, client.get_ports(is_audio=True), int(client.samplerate))
        finally:
            client.close()

    def refresh(self, *, idle: bool = False) -> bool:
        return True  # JACK lists the ports as they are

    def watch(self, on_change: Callable[[], None]) -> JackWatch | None:
        """Watch the server's ports through a client of its own; ``None`` when no server answers."""
        client = connect(f"{CLIENT_PREFIX} watch")
        if client is None:
            return None
        return JackWatch(client, on_change)

    def revive(self, kind: Kind, device: str) -> bool:
        """Suspend and resume the device through PipeWire's Pulse layer (``pulse``); revived in place.

        Raises:
            Refusal: ``pactl`` is not there, no Pulse server answers, or it lists no such device.
        """
        pulse.suspend_and_resume(kind, device)
        return True

    def output_backend(self, *, python_callbacks: bool = False) -> JackOutputBackend:
        return JackOutputBackend()  # Python callbacks only, until JACK's are in C (#323 slice 4)

    def input_backend(self, *, python_callbacks: bool = False) -> JackInputBackend:
        return JackInputBackend()  # Python callbacks only, until JACK's are in C (#323 slice 4)


class JackWatch:
    """A client with no ports that calls ``on_change`` when any port comes or goes, or the server stops.

    JACK calls it on its notification thread. The client is active, so the server tells it.
    """

    def __init__(self, client: Any, on_change: Callable[[], None]) -> None:
        self._client = client
        self._on_change = on_change
        self._alive = True
        client.set_port_registration_callback(self._on_port, only_available=False)
        client.set_shutdown_callback(self._on_shutdown)
        client.activate()

    @property
    def alive(self) -> bool:
        return self._alive

    def close(self) -> None:
        self._alive = False
        try:
            self._client.deactivate()
            self._client.close()
        except Exception:
            # Teardown: a client whose server is gone cannot be closed, and dies with the process.
            logger.debug("closing the JACK watch failed", exc_info=True)

    def _on_port(self, port: Any, register: bool) -> None:
        self._on_change()

    def _on_shutdown(self, status: Any, reason: str) -> None:
        self._alive = False
        self._on_change()


def catalogue(
    kind: Kind, ports: Iterable[Any], sample_rate: int
) -> tuple[list[DeviceEntry], DeviceEntry | None]:
    """Return the ``kind`` entries of JACK's ``ports``, one per client, and the default one.

    Args:
        kind: The direction.
        ports: ``jack.Client.get_ports(is_audio=True)``: each with ``name``, ``shortname``,
            ``is_input``, ``is_output`` and ``is_physical``.
        sample_rate: The server's sample rate.

    Returns:
        The entries in JACK's order, and the entry of the first physical port, which a JACK
        program connects to by default; PipeWire lists its default device first.
    """
    groups, default = _grouped(kind, ports)
    entries = [
        DeviceEntry(
            index=index,
            name=client,
            host_api=HOST_API,
            channels=len(names),
            reported=len(names),
            sample_rate=sample_rate,
            open_ended=False,
            offered=True,
        )
        for index, (client, names) in enumerate(groups.items())
    ]
    return entries, next((entry for entry in entries if entry.name == default), None)


def _grouped(kind: Kind, ports: Iterable[Any]) -> tuple[dict[str, list[str]], str | None]:
    """Return the ``kind`` port names of each client, and the client of the first physical port."""
    groups: dict[str, list[str]] = {}
    default: str | None = None
    for port in ports:
        client = port.name[: -len(port.shortname) - 1]
        if client.startswith(CLIENT_PREFIX):
            continue
        if kind == "input":
            if not port.is_output or port.shortname.startswith(_MONITOR):
                continue
        elif not port.is_input:
            continue
        groups.setdefault(client, []).append(port.name)
        if default is None and port.is_physical:
            default = client
    return groups, default


def _what(kind: Kind, device: str | int | None) -> str:
    return f"the default {kind} device" if device is None else f"the {kind} device '{device}'"


def _client(kind: Kind, device: str | int | None, role: str) -> Any:
    """Return a new client for a ``kind`` stream of ``device``.

    Raises:
        Refusal: No JACK server answers.
    """
    client = connect(f"{CLIENT_PREFIX} {role}")
    if client is None:
        raise Refusal(
            f"Cannot open {_what(kind, device)}: the sound server does not answer through JACK. On "
            "Linux PipeWire's JACK layer (pipewire-jack) serves it."
        )
    return client


def _device_ports(client: Any, kind: Kind, device: str | int | None) -> list[str]:
    """Return the port names of ``device``, the default device for ``None``, an index's for an int.

    Raises:
        Refusal: JACK lists no such device.
    """
    groups, default = _grouped(kind, client.get_ports(is_audio=True))
    if isinstance(device, int):
        name = list(groups)[device] if 0 <= device < len(groups) else None
    else:
        name = default if device is None else device
    if name is None or name not in groups:
        raise Refusal(f"Cannot open {_what(kind, device)}: no such device. Is it plugged in?")
    return groups[name]


def _check_rate(client: Any, kind: Kind, device: str | int | None, sample_rate: int) -> None:
    if sample_rate != int(client.samplerate):
        raise Refusal(
            f"Cannot open {_what(kind, device)} at {sample_rate} Hz: the sound server runs every "
            f"device at {int(client.samplerate)} Hz; choose the device default."
        )


class JackInputBackend:
    """Input through a JACK client of its own per stream."""

    def device_info(self, device: str | int | None) -> tuple[int, int]:
        client = _client("input", device, "devices")
        try:
            return int(client.samplerate), len(_device_ports(client, "input", device))
        finally:
            client.close()

    def open(
        self,
        device: str | int | None,
        sample_rate: int,
        channels: int,
        block_size: int,
        callback: InputCallback,
    ) -> InputStream:
        client = _client("input", device, "Device In")
        stream: _JackInput | None = None
        try:
            _check_rate(client, "input", device, sample_rate)
            stream = _JackInput(
                client, _device_ports(client, "input", device)[:channels], block_size, callback
            )
        finally:
            if stream is None:
                client.close()
        return stream


class _JackStream:
    """A JACK client of its own, linked to a device's ports while it runs.

    The sound system ends the stream by stopping the server, or by taking away the device's
    ports, when it is unplugged; ``failure`` then says which. PipeWire runs an unlinked client on
    another device's clock, so a device that went away would otherwise only deliver silence.
    """

    def __init__(self, client: Any) -> None:
        self._jack = _jack()
        self._client = client
        self._own = f"{client.name}:"  # the start of this client's port names
        self._links: list[tuple[Any, Any]] = []  # (source, destination) linked at start
        self._stopping = False
        self.failure: str | None = None
        client.set_shutdown_callback(self._on_shutdown)
        client.set_port_connect_callback(self._on_connect, only_available=False)

    def start(self) -> None:
        self._stopping = False
        self._client.activate()
        for source, destination in self._links:
            self._client.connect(source, destination)

    def stop(self) -> None:
        self._stopping = True  # the links deactivate() takes away are this stream's own doing
        self._client.deactivate()

    def close(self) -> None:
        self._client.close()

    def _on_shutdown(self, status: Any, reason: str) -> None:
        self.failure = f"the sound server stopped ({reason})" if reason else "the sound server stopped"

    def _on_connect(self, a: Any, b: Any, connect: bool) -> None:
        # A port that went away is None.
        if connect or self._stopping:
            return
        if any(port is not None and port.name.startswith(self._own) for port in (a, b)):
            self.failure = "the device went away (was it unplugged?)"

    def _fail(self, what: str, exc: Exception) -> Any:
        """Record that the stream failed in JACK's thread; return the exception that ends it there."""
        logger.exception("%s through JACK failed", what)
        self.failure = f"{what.lower()} failed: {exc}"
        return self._jack.CallbackExit()


class _JackInput(_JackStream):
    """A JACK client recording ``sources``, in blocks of ``block_size`` frames whatever the period."""

    def __init__(self, client: Any, sources: list[str], block_size: int, callback: InputCallback) -> None:
        super().__init__(client)
        self._block_size = block_size
        self._callback = callback
        self._ports = [client.inports.register(f"in_{n}") for n in range(1, len(sources) + 1)]
        self._links = list(zip(sources, self._ports, strict=True))
        self._pending = np.zeros((0, len(sources)), dtype=np.float32)  # frames short of a block
        self._lost_input = False
        # A block reaches the callback one period after the device took it in.
        self._latency = client.blocksize / client.samplerate
        client.set_process_callback(self._process)
        client.set_xrun_callback(self._on_xrun)

    #: The callback is Python's (``InputStream.delivered``).
    delivered: int | None = None

    @property
    def latency(self) -> float:
        return self._latency

    def start(self) -> None:
        # Started again after a pause: the frames short of a block are from before it.
        self._pending = self._pending[:0]
        self._lost_input = False
        super().start()

    def _process(self, frames: int) -> None:
        # JACK's thread, at every period: copies and puts, nothing that waits.
        try:
            data = np.stack([port.get_array() for port in self._ports], axis=1)
            if len(self._pending):
                data = np.concatenate((self._pending, data))
            whole = len(data) - len(data) % self._block_size
            for start in range(0, whole, self._block_size):
                # JACK reports lost input by its xruns, without a count of frames.
                self._callback(data[start : start + self._block_size], self._lost_input, 0)
                self._lost_input = False
            self._pending = data[whole:]
        except Exception as exc:
            # Boundary: JACK's thread. The stream ends here, and DeviceInput raises the failure.
            raise self._fail("Recording", exc) from exc

    def _on_xrun(self, delay_usecs: float) -> None:
        self._lost_input = True


class JackOutputBackend:
    """Output through a JACK client of its own per stream."""

    def device_info(self, device: str | int | None) -> tuple[int, int]:
        client = _client("output", device, "devices")
        try:
            return int(client.samplerate), len(_device_ports(client, "output", device))
        finally:
            client.close()

    def open(
        self, device: str | int | None, sample_rate: int, channels: int, latency: float | None = None
    ) -> OutputStream:
        client = _client("output", device, "Device Out")
        stream: _JackOutput | None = None
        try:
            _check_rate(client, "output", device, sample_rate)
            stream = _JackOutput(client, _device_ports(client, "output", device)[:channels], latency)
        finally:
            if stream is None:
                client.close()
        return stream


class _JackOutput(_JackStream):
    """A JACK client playing on ``targets`` what ``write`` puts in its ring.

    The ring holds ``buffer_frames``: what the Device Buffer asks for, and at least two periods. At
    each period JACK's thread takes a period from it, so the room ``write_available`` reports grows
    by a period at a time, as a device's does.
    """

    #: The callback is Python's (``OutputStream.delivered``).
    delivered: int | None = None

    def __init__(self, client: Any, targets: list[str], latency: float | None) -> None:
        super().__init__(client)
        self._channels = len(targets)
        self._frame_bytes = _SAMPLE_BYTES * self._channels
        self._asked = round(latency * client.samplerate) if latency else 0
        self._fill = self._fill_for(int(client.blocksize))
        capacity = max(self._fill, _MIN_PERIODS * _MAX_PERIOD) + 1
        self._ring = self._jack.RingBuffer(capacity * self._frame_bytes)
        self._ports = [client.outports.register(f"out_{n}") for n in range(1, self._channels + 1)]
        self._links = list(zip(self._ports, targets, strict=True))
        self._played = False  # the ring ran dry only once something played
        self._ran_dry = False
        client.set_process_callback(self._process)
        client.set_blocksize_callback(self._on_blocksize)

    @property
    def buffer_frames(self) -> int:
        return self._fill

    @property
    def write_available(self) -> int:
        queued = self._ring.read_space // self._frame_bytes
        return max(0, min(self._fill - queued, self._ring.write_space // self._frame_bytes))

    def start(self) -> None:
        # Started again after a pause: what the ring still holds is from before it, and never plays.
        # Nothing reads or writes it now: the client is inactive, and the Line feeds no more.
        self._ring.reset()
        self._played = False
        self._ran_dry = False
        super().start()

    def write(self, data: np.ndarray) -> bool:
        self._ring.write(np.ascontiguousarray(data, dtype=np.float32).tobytes())
        ran_dry, self._ran_dry = self._ran_dry, False
        return ran_dry

    def _fill_for(self, period: int) -> int:
        return max(self._asked, _MIN_PERIODS * period)

    def _process(self, frames: int) -> None:
        # JACK's thread, at every period: a read from the ring, nothing that waits.
        try:
            size = min(self._ring.read_space, frames * self._frame_bytes)
            size -= size % self._frame_bytes
            data = np.frombuffer(self._ring.read(size), dtype=np.float32).reshape(-1, self._channels)
            played = len(data)
            for channel, port in enumerate(self._ports):
                out = port.get_array()
                out[:played] = data[:, channel]
                out[played:] = 0.0
            if played < frames and self._played:
                self._ran_dry = True
            self._played = self._played or played > 0
        except Exception as exc:
            # Boundary: JACK's thread. The stream ends here, and DeviceOutput raises the failure.
            raise self._fail("Playing", exc) from exc

    def _on_blocksize(self, blocksize: int) -> None:
        self._fill = self._fill_for(blocksize)
