"""Sound devices through PortAudio (``sounddevice``): macOS, Windows, and Linux without JACK.

PortAudio lists every entry of every host API, and some of them don't work on the system they
run on: on Linux with a sound server, the ALSA cards (``hw:``), which the server holds, and
ALSA's plugins, which are the server's default device again; on Windows, the same device once
per host API. ``catalogue`` keeps the entries that work and works out what each one delivers,
from what PortAudio reports.

PortAudio reads its device list once, when it starts; ``refresh`` restarts it, which it can only
while no stream of the process is open.
"""

from __future__ import annotations

import gc
import logging
import sys
import threading
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any, Literal

import numpy as np

from haybale_audio.io.devices import DeviceEntry, Kind, SoundServer, find, sound_server
from haybale_audio.io.streams import DeviceWatch, InputCallback, InputStream, OutputStream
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

#: Held while a stream opens and while PortAudio restarts, so a refresh cannot pull the device list
#: from under a stream being opened.
_PORTAUDIO = threading.Lock()


class PortAudioSystem:
    """The sound devices as PortAudio lists them, filtered per platform (``catalogue``)."""

    def entries(self, kind: Kind) -> tuple[list[DeviceEntry], DeviceEntry | None]:
        try:
            import sounddevice as sd  # optional: needs the PortAudio library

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
            info = sd.query_devices(_index(device, "output"), "output")
        except ValueError as exc:  # no device of that name
            raise _open_refusal("output", device, exc) from exc.with_traceback(None)
        return int(info["default_samplerate"]), int(info["max_output_channels"])

    def open(
        self, device: str | int | None, sample_rate: int, channels: int, latency: float | None = None
    ) -> OutputStream:
        import sounddevice as sd  # optional: needs the PortAudio library

        index = _index(device, "output")
        with _PORTAUDIO:
            try:
                stream = sd.OutputStream(
                    device=index,
                    samplerate=sample_rate,
                    channels=channels,
                    dtype="float32",
                    latency=latency if latency is not None else "high",
                    extra_settings=_extra_settings(sd, index, "output"),
                )
            except sd.PortAudioError as exc:
                # Without its traceback: the traceback holds the stream that failed to open, which
                # would count as open, and so block a refresh, for as long as the Refusal is kept.
                raise _open_refusal("output", device, exc) from exc.with_traceback(None)
        return _PortAudioOutput(stream, sample_rate)


class _PortAudioOutput:
    """An ``sounddevice`` output stream with the buffer size in frames."""

    #: PortAudio reports a device that stops by its error on the next call instead.
    failure: str | None = None

    def __init__(self, stream: Any, sample_rate: int) -> None:
        self._stream = stream
        self._sample_rate = sample_rate

    def start(self) -> None:
        self._stream.start()

    def stop(self) -> None:
        self._stream.stop()

    def close(self) -> None:
        self._stream.close()

    @property
    def buffer_frames(self) -> int:
        return round(self._stream.latency * self._sample_rate)

    @property
    def write_available(self) -> int:
        return int(self._stream.write_available)

    def write(self, data: np.ndarray) -> bool:
        return bool(self._stream.write(data))


class PortAudioInputBackend:
    """Input through PortAudio; ``sounddevice`` loads on first use."""

    def device_info(self, device: str | int | None) -> tuple[int, int]:
        import sounddevice as sd  # optional: needs the PortAudio library

        try:
            info = sd.query_devices(_index(device, "input"), "input")
        except ValueError as exc:  # no device of that name
            raise _open_refusal("input", device, exc) from exc.with_traceback(None)
        return int(info["default_samplerate"]), _capture_channels(sd, info)

    def open(
        self,
        device: str | int | None,
        sample_rate: int,
        channels: int,
        block_size: int,
        callback: InputCallback,
    ) -> InputStream:
        import sounddevice as sd  # optional: needs the PortAudio library

        gaps = AdcGaps(sample_rate)

        def on_audio(indata: np.ndarray, frames: int, time: Any, status: Any) -> None:
            missed = gaps.missed(float(time.inputBufferAdcTime), frames)
            callback(indata, bool(status.input_overflow), missed)

        index = _index(device, "input")
        with _PORTAUDIO:
            try:
                stream = sd.InputStream(
                    device=index,
                    samplerate=sample_rate,
                    channels=channels,
                    dtype="float32",
                    blocksize=block_size,
                    latency="low",
                    callback=on_audio,
                    extra_settings=_extra_settings(sd, index, "input"),
                )
            except sd.PortAudioError as exc:
                # Without its traceback, as on output: the failed stream would block a refresh.
                raise _open_refusal("input", device, exc) from exc.with_traceback(None)
        return _PortAudioInput(stream, gaps)


class AdcGaps:
    """Counts the input frames a device never delivered, from the ADC time of each block.

    While the program holds the interpreter, PortAudio's callback waits for it, and Core Audio
    drops the cycles it missed without flagging them. The block after the wait was recorded
    later than the last block's end: the frames between are gone. A host API that reports no time
    (0) counts nothing.

    Example:
        >>> gaps = AdcGaps(48000)
        >>> gaps.missed(1.0, 256), gaps.missed(1.0 + 256 / 48000, 256)
        (0, 0)
        >>> gaps.missed(1.0 + 1024 / 48000, 256)
        512
    """

    def __init__(self, sample_rate: int) -> None:
        self._rate = sample_rate
        self._next: float | None = None
        """The ADC time the next block starts at when nothing is lost; ``None`` before a first."""

    def reset(self) -> None:
        """Forget the last block: a stream started again after a pause has a gap that is no loss."""
        self._next = None

    def missed(self, adc_time: float, frames: int) -> int:
        """Return the frames missing before a block of ``frames`` recorded at ``adc_time`` seconds."""
        expected = self._next
        self._next = adc_time + frames / self._rate if adc_time > 0 else None
        if expected is None or self._next is None:
            return 0
        gap = round((adc_time - expected) * self._rate)
        # Half a block of tolerance: the clock's rounding is no loss, and a clock that went back
        # (the device restarted) only sets the next expected time.
        return gap if gap > frames // 2 else 0


class _PortAudioInput:
    """An ``sounddevice`` input stream."""

    #: PortAudio reports a device that stops by its silence.
    failure: str | None = None

    def __init__(self, stream: Any, gaps: AdcGaps) -> None:
        self._stream = stream
        self._gaps = gaps

    def start(self) -> None:
        self._gaps.reset()
        self._stream.start()

    def stop(self) -> None:
        self._stream.stop()

    def close(self) -> None:
        self._stream.close()

    @property
    def latency(self) -> float:
        return float(self._stream.latency)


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
    kinds = (sd.InputStream, sd.OutputStream, sd.RawInputStream, sd.RawOutputStream)
    return any(isinstance(obj, kinds) and not obj.closed for obj in gc.get_objects())


def _entries(sd: Any, kind: Kind) -> list[DeviceEntry]:
    return catalogue(kind, sd.query_devices(), list(sd.query_hostapis()), sys.platform, sound_server())


def _index(device: str | int | None, kind: Kind) -> str | int | None:
    """Turn a device name into the index of its ``kind`` entry, an offered one first.

    ``None`` is the System default: PortAudio's default device, except where the menus do not offer
    that one (``default_index``).
    """
    import sounddevice as sd  # optional: needs the PortAudio library

    if device is None:
        return default_index(kind, list(sd.query_hostapis()), sys.platform)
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
    api = sd.query_hostapis(sd.query_devices(index, kind)["hostapi"])["name"]
    # WASAPI's shared mode refuses any rate but the device's own unless it converts.
    return sd.WasapiSettings(auto_convert=True) if api == WASAPI else None
