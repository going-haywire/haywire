"""Sound devices through PortAudio (``sounddevice``): macOS, Windows, and Linux without JACK.

PortAudio lists every entry of every host API, and some of them don't work on the system they
run on: on Linux with a sound server, the ALSA cards (``hw:``), which the server holds, and
ALSA's plugins, which are the server's default device again; on Windows, the same device once
per host API. ``catalogue`` keeps the entries that work and works out what each one delivers,
from what PortAudio reports.

PortAudio reads its device list once, when it starts; ``refresh`` restarts it, which it can only
while no stream of the process is open. Every call that reads the device list holds ``_PORTAUDIO``,
as the restart does: a query while another thread restarts PortAudio crashes the process.
"""

from __future__ import annotations

import gc
import logging
import sys
import threading
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any, Literal

from haybale_audio.io.devices import DeviceEntry, Kind, SoundServer, find, sound_server
from haybale_audio.io.rings import PyMixer, PyRing
from haybale_audio.io.rt_streams import RtInput, RtOutput, rt_library
from haybale_audio.io.streams import DeviceWatch, InputCallback, InputStream, OutputRing, OutputStream
from haywire.api import Refusal

logger = logging.getLogger(__name__)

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

#: What a PortAudio error code means for the person who chose the device.
_PORTAUDIO_ADVICE = {
    -9985: (
        "it is unavailable: another program or the sound server holds it. On Linux an entry with "
        "'hw:' in its name is the sound card itself, which PipeWire or PulseAudio keeps; choose the "
        "entry without 'hw:'"
    ),
    -9996: "no such device: plug it in, then press refresh beside the device list",
    -9997: "it does not support this sample rate; choose another or the device default",
    -9998: "it does not have this many channels; choose fewer",
}

#: Frames the blocking fallback moves from the rings to PortAudio at a time.
FALLBACK_CHUNK = 256
#: Seconds the blocking fallback's threads sleep while the device has no room, or no input.
FALLBACK_WAIT_S = 0.002

#: Held while PortAudio restarts, while a stream opens, and while anything reads the device list: a
#: query during a restart crashes the process (a segmentation fault, #641). Reentrant: a stream opens
#: and its device is looked up in one hold, so a restart cannot renumber the devices in between.
#: Taken last: nothing holding it takes another lock of haybale-audio.
_PORTAUDIO = threading.RLock()


class PortAudioSystem:
    """The sound devices as PortAudio lists them, filtered per platform (``catalogue``)."""

    def entries(self, kind: Kind) -> tuple[list[DeviceEntry], DeviceEntry | None]:
        try:
            import sounddevice as sd  # optional: needs the PortAudio library

            with _PORTAUDIO:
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

    def refresh(self, *, idle: bool = False) -> bool:
        """Restart PortAudio so it reads the sound devices again; return whether it did.

        A restart ends every open stream of the process, so while any stream is open nothing
        happens and ``False`` is returned. ``idle``: the caller knows none is (no Line is open),
        which spares the look for one, a full garbage collection.
        """
        try:
            import sounddevice as sd  # optional: needs the PortAudio library
        except Exception:
            # Optional feature: without PortAudio there is no device list to refresh.
            logger.debug("sound devices not refreshed", exc_info=True)
            return False
        with _PORTAUDIO:
            if not idle and _a_stream_is_open(sd):
                logger.warning("Sound devices not refreshed: a sound device is in use; stop it first")
                return False
            sd._terminate()
            sd._initialize()
        return True

    def watch(self, on_change: Callable[[], None]) -> DeviceWatch | None:
        """Return ``None``: PortAudio reports no devices coming or going; ``refresh`` reads them again."""
        return None

    def revive(self, kind: Kind, device: str) -> bool:
        """Return ``False``: PortAudio can only open the stream again, which the caller does."""
        return False

    def output_backend(self) -> PortAudioOutputBackend:
        return PortAudioOutputBackend()

    def input_backend(self) -> PortAudioInputBackend:
        return PortAudioInputBackend()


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


class PortAudioOutputBackend:
    """Output through PortAudio; ``sounddevice`` loads on first use."""

    def device_info(self, device: str | int | None) -> tuple[int, int]:
        import sounddevice as sd  # optional: needs the PortAudio library

        try:
            with _PORTAUDIO:
                info = sd.query_devices(_index(device, "output"), "output")
        except ValueError as exc:  # no device of that name
            raise _open_refusal("output", device, exc) from exc.with_traceback(None)
        return int(info["default_samplerate"]), int(info["max_output_channels"])

    def open(
        self, device: str | int | None, sample_rate: int, channels: int, latency: float | None = None
    ) -> OutputStream:
        import sounddevice as sd  # optional: needs the PortAudio library

        rt = rt_library()
        with _PORTAUDIO:
            index = _index(device, "output")
            try:
                if rt is not None:
                    return RtOutput(
                        rt,
                        sd,
                        index,
                        sample_rate,
                        channels,
                        extra_settings=_extra_settings(sd, index, "output"),
                    )
                stream = sd.OutputStream(
                    device=index,
                    samplerate=sample_rate,
                    channels=channels,
                    dtype="float32",
                    latency="high" if latency is None else latency,
                    extra_settings=_extra_settings(sd, index, "output"),
                )
            except sd.PortAudioError as exc:
                # Without its traceback: the traceback holds the stream that failed to open, which
                # would count as open, and so block a refresh, for as long as the Refusal is kept.
                raise _open_refusal("output", device, exc) from exc.with_traceback(None)
        return BlockingOutput(stream, channels)


class BlockingOutput:
    """PortAudio's blocking output stream, fed with the sum of the rings by a thread of its own.

    Implements ``OutputStream``: the fallback where haywire-audiocore's library does not load.
    PortAudio's own ring holds the Minimum latency (``holds_buffer``) and its callback plays it
    without the interpreter; the thread moves ``FALLBACK_CHUNK`` frames whenever it has room. Its
    size follows PortAudio's rules for each host API, in coarse steps.
    """

    #: PortAudio reports a device that stops by its error on the next write instead.
    failure: str | None = None
    #: PortAudio's ring holds the Minimum latency.
    holds_buffer = True

    def __init__(self, stream: Any, channels: int) -> None:
        self._stream = stream
        self._mixer = PyMixer(channels)
        self._running = threading.Event()
        self._closed = threading.Event()
        self._thread = threading.Thread(target=self._feed, name="audio-out-blocking", daemon=True)
        self._thread.start()

    @property
    def latency(self) -> float:
        return float(self._stream.latency)

    @property
    def delivered(self) -> int:
        return self._mixer.delivered

    @property
    def period_frames(self) -> int:
        return self._mixer.period_frames

    def ring(self, frames: int) -> PyRing:
        return self._mixer.ring(frames)

    def play(self, ring: OutputRing) -> None:
        assert isinstance(ring, PyRing)
        self._mixer.add(ring)

    def pause(self, ring: OutputRing) -> None:
        assert isinstance(ring, PyRing)
        self._mixer.remove(ring)
        ring.reset()

    def drop(self, ring: OutputRing) -> None:
        assert isinstance(ring, PyRing)
        self._mixer.remove(ring)

    def start(self) -> None:
        self._stream.start()
        self._running.set()

    def stop(self) -> None:
        self._running.clear()
        self._stream.stop()

    def close(self) -> None:
        self._running.clear()
        self._closed.set()
        self._thread.join(timeout=2.0)
        self._mixer.clear()
        self._stream.close()

    def _feed(self) -> None:
        while not self._closed.is_set():
            if not self._running.is_set():
                self._closed.wait(FALLBACK_WAIT_S)
                continue
            try:
                if self._stream.write_available < FALLBACK_CHUNK:
                    self._closed.wait(FALLBACK_WAIT_S)
                    continue
                self._stream.write(self._mixer.mix(FALLBACK_CHUNK))
            except Exception as exc:
                # Boundary: the device's writer. The Line sees ``failure`` and closes.
                if self._running.is_set():
                    self.failure = f"playing failed: {exc}"
                    return


class PortAudioInputBackend:
    """Input through PortAudio; ``sounddevice`` loads on first use.

    Its streams' callbacks are haywire-audiocore's C callbacks (``rt_streams``) where that library
    loads; elsewhere PortAudio's blocking stream, read by a thread of its own (``BlockingInput``).
    """

    def device_info(self, device: str | int | None) -> tuple[int, int]:
        import sounddevice as sd  # optional: needs the PortAudio library

        try:
            with _PORTAUDIO:
                info = sd.query_devices(_index(device, "input"), "input")
                channels = _capture_channels(sd, info)
        except ValueError as exc:  # no device of that name
            raise _open_refusal("input", device, exc) from exc.with_traceback(None)
        return int(info["default_samplerate"]), channels

    def open(
        self,
        device: str | int | None,
        sample_rate: int,
        channels: int,
        block_size: int,
        callback: InputCallback,
    ) -> InputStream:
        import sounddevice as sd  # optional: needs the PortAudio library

        rt = rt_library()
        with _PORTAUDIO:
            index = _index(device, "input")
            try:
                if rt is not None:
                    return RtInput(
                        rt,
                        sd,
                        index,
                        sample_rate,
                        channels,
                        block_size,
                        callback,
                        extra_settings=_extra_settings(sd, index, "input"),
                    )
                stream = sd.InputStream(
                    device=index,
                    samplerate=sample_rate,
                    channels=channels,
                    dtype="float32",
                    blocksize=block_size,
                    latency="high",
                    extra_settings=_extra_settings(sd, index, "input"),
                )
            except sd.PortAudioError as exc:
                # Without its traceback, as on output: the failed stream would block a refresh.
                raise _open_refusal("input", device, exc) from exc.with_traceback(None)
        return BlockingInput(stream, block_size, callback)


class BlockingInput:
    """PortAudio's blocking input stream, read by a thread of its own: the fallback without the C library.

    Implements ``InputStream``. PortAudio's callback records into PortAudio's own ring without the
    interpreter; the thread reads whole blocks of ``block_size`` and hands each to ``callback``
    with PortAudio's overflow flag. It cannot tell how much input was lost (``missed`` is 0).
    """

    #: PortAudio reports a device that stops by its silence.
    failure: str | None = None
    #: No C callback counts what the device delivers.
    delivered: int | None = None

    def __init__(self, stream: Any, block_size: int, callback: InputCallback) -> None:
        self._stream = stream
        self._block = block_size
        self._callback = callback
        self._running = threading.Event()
        self._closed = threading.Event()
        self._thread = threading.Thread(target=self._read, name="audio-in-blocking", daemon=True)
        self._thread.start()

    @property
    def latency(self) -> float:
        return float(self._stream.latency)

    def start(self) -> None:
        self._stream.start()
        self._running.set()

    def stop(self) -> None:
        self._running.clear()
        self._stream.stop()

    def close(self) -> None:
        self._running.clear()
        self._closed.set()
        self._thread.join(timeout=2.0)
        self._stream.close()

    def _read(self) -> None:
        while not self._closed.is_set():
            if not self._running.is_set() or self._stream.read_available < self._block:
                self._closed.wait(FALLBACK_WAIT_S)
                continue
            try:
                data, overflowed = self._stream.read(self._block)
                self._callback(data, bool(overflowed), 0)
            except Exception:
                # Boundary: the reader thread. A failing read or callback must not end the recording.
                if self._running.is_set():
                    logger.exception("the audio input reader failed; it reads on")
                    self._closed.wait(FALLBACK_WAIT_S)


def _open_refusal(kind: Literal["input", "output"], device: str | int | None, exc: Exception) -> Refusal:
    """Say in plain words why ``device`` did not open, from the sound system's error ``exc``."""
    what = f"the default {kind} device" if device is None else f"the {kind} device '{device}'"
    code = exc.args[1] if len(exc.args) > 1 else None  # PortAudioError carries (message, code, ...)
    advice = _PORTAUDIO_ADVICE.get(code) if isinstance(code, int) else None
    if advice is None and isinstance(exc, ValueError):
        advice = _PORTAUDIO_ADVICE[-9996]
    reason = advice or str(exc.args[0] if exc.args else exc)
    return Refusal(f"Cannot open {what}: {reason}.")


def _a_stream_is_open(sd: Any) -> bool:
    # The open streams are found among the live objects, not counted: a counter in this module would
    # start again at 0 on a hot reload while the streams it counted stay open.
    # A stream that failed to open is left in a cycle with its callback, never closed: collect it
    # first. Only a refresh click pays for the collection.
    gc.collect()
    # The base class: an input with the C callback (``rt_streams``) is one of its own.
    return any(isinstance(obj, sd._StreamBase) and not obj.closed for obj in gc.get_objects())


def _entries(sd: Any, kind: Kind) -> list[DeviceEntry]:
    with _PORTAUDIO:
        devices, host_apis = list(sd.query_devices()), list(sd.query_hostapis())
    return catalogue(kind, devices, host_apis, sys.platform, sound_server())


def _index(device: str | int | None, kind: Kind) -> str | int | None:
    """Turn a device name into the index of its ``kind`` entry, an offered one first.

    ``None`` is the System default: PortAudio's default device, except where the menus do not offer
    that one (``default_index``).
    """
    import sounddevice as sd  # optional: needs the PortAudio library

    if device is None:
        with _PORTAUDIO:
            host_apis = list(sd.query_hostapis())
        return default_index(kind, host_apis, sys.platform)
    if not isinstance(device, str):
        return device
    entry = find(device, _entries(sd, kind))
    return entry.index if entry is not None else device  # PortAudio matches a part of a name


def _capture_channels(sd: Any, info: Any) -> int:
    """Return the channels the input entry ``info`` delivers, without a sound server's monitor."""
    entry = next((e for e in _entries(sd, "input") if e.index == info["index"]), None)
    if entry is None or entry.channels <= 0:  # an entry not offered: what it reports
        return int(info["max_input_channels"])
    return entry.channels


def _extra_settings(sd: Any, index: str | int | None, kind: Kind) -> Any:
    """Return the host API settings the stream needs: WASAPI converts the sample rate."""
    if not isinstance(index, int):
        return None
    with _PORTAUDIO:
        api = sd.query_hostapis(sd.query_devices(index, kind)["hostapi"])["name"]
    # WASAPI's shared mode refuses any rate but the device's own unless it converts.
    return sd.WasapiSettings(auto_convert=True) if api == WASAPI else None
