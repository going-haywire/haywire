"""Playing AudioBlocks on a sound device, and taking them from one."""

from __future__ import annotations

import gc
import logging
import math
import queue
import statistics
import sys
import threading
from collections import deque
from collections.abc import Callable, Sequence
from typing import Any, Literal, Protocol

import numpy as np

from haybale_audio.dsp.buffer import PullBuffer
from haybale_audio.io.devices import (
    WASAPI,
    catalogue,
    current_entries,
    default_index,
    find,
    label,
    sound_server,
)
from haybale_audio.value import AudioBlock
from haywire.api import Refusal

logger = logging.getLogger(__name__)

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

#: Frames written to the device at a time.
CHUNK_FRAMES = 256
#: Seconds the feeding thread sleeps while it waits for room on the device, or for audio the device
#: buffer can still bridge.
WAIT_SECONDS = 0.002
#: Device periods the measured period is the median of.
PERIOD_SAMPLES = 32
#: Seconds of the flow's jitter the queue covers beyond one device period (spikes S2b, S7).
JITTER_SECONDS = 0.020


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


class SoundDeviceBackend:
    """Output through PortAudio; ``sounddevice`` loads on first use."""

    def device_info(self, device: str | int | None) -> tuple[int, int]:
        import sounddevice as sd

        try:
            info = sd.query_devices(_index(device, "output"), "output")
        except ValueError as exc:  # no device of that name
            raise _open_refusal("output", device, exc) from exc.with_traceback(None)
        return int(info["default_samplerate"]), int(info["max_output_channels"])

    def open(
        self, device: str | int | None, sample_rate: int, channels: int, latency: float | None = None
    ) -> OutputStream:
        import sounddevice as sd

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


def _open_refusal(kind: Literal["input", "output"], device: str | int | None, exc: Exception) -> Refusal:
    """Say in plain words why ``device`` did not open, from the sound system's error ``exc``."""
    what = f"the default {kind} device" if device is None else f"the {kind} device '{device}'"
    code = exc.args[1] if len(exc.args) > 1 else None  # PortAudioError carries (message, code, ...)
    advice = _PORTAUDIO_ADVICE.get(code) if isinstance(code, int) else None
    if advice is None and isinstance(exc, ValueError):
        advice = _PORTAUDIO_ADVICE[-9996]
    reason = advice or str(exc.args[0] if exc.args else exc)
    return Refusal(f"Cannot open {what}: {reason}.")


#: The Device setting's entry for the device the sound system chooses.
DEFAULT_DEVICE = "System default"


def device_options(kind: Literal["input", "output"], current: str | None = None) -> dict[str, str]:
    """Return the Device menu: each entry's name, the value saved, with what it delivers as its label.

    The first entry is ``DEFAULT_DEVICE``. Only the entries that work on this system are listed
    (``devices.catalogue``); ``current``, a saved name no longer listed, stays in the menu marked
    as such. Only ``DEFAULT_DEVICE`` (and ``current``) without a sound system.
    """
    entries, default = current_entries(kind)
    options = {DEFAULT_DEVICE: _default_label(default, kind)}
    for entry in entries:
        if entry.offered and entry.name not in options:
            options[entry.name] = label(entry, kind, sys.platform)
    if current and current not in options:
        options[current] = f"{current} (not listed: may not work)"
    return options


def refreshed_device_options(kind: Literal["input", "output"], current: str | None = None) -> dict[str, str]:
    """Read the sound devices again (see ``refresh_devices``), then return ``device_options``."""
    refresh_devices()
    return device_options(kind, current)


def _default_label(default: Any, kind: Literal["input", "output"]) -> str:
    if default is None:
        return DEFAULT_DEVICE
    return label(default, kind, sys.platform).replace(default.name, DEFAULT_DEVICE, 1)


def refresh_devices() -> bool:
    """Restart PortAudio so it reads the sound devices again; return whether it did.

    PortAudio reads its device list once, when it starts, so a device plugged in later is missing
    until it restarts. A restart ends every open stream of the process, so while any stream is open
    nothing happens and ``False`` is returned.
    """
    try:
        import sounddevice as sd
    except Exception:
        # Optional feature: without PortAudio there is no device list to refresh.
        logger.debug("sound devices not refreshed", exc_info=True)
        return False
    with _PORTAUDIO:
        if _a_stream_is_open(sd):
            logger.warning("Sound devices not refreshed: a sound device is in use; stop it first")
            return False
        sd._terminate()
        sd._initialize()
    return True


def _a_stream_is_open(sd: Any) -> bool:
    # The open streams are found among the live objects, not counted: a counter in this module would
    # start again at 0 on a hot reload while the streams it counted stay open.
    # A stream that failed to open is left in a cycle with its callback, never closed: collect it
    # first. Only a refresh click pays for the collection.
    gc.collect()
    kinds = (sd.InputStream, sd.OutputStream, sd.RawInputStream, sd.RawOutputStream)
    return any(isinstance(obj, kinds) and not obj.closed for obj in gc.get_objects())


def _entries(sd: Any, kind: Literal["input", "output"]) -> list[Any]:
    return catalogue(kind, sd.query_devices(), list(sd.query_hostapis()), sys.platform, sound_server())


def _index(device: str | int | None, kind: Literal["input", "output"]) -> str | int | None:
    """Turn a device name into the index of its ``kind`` entry, an offered one first.

    ``None`` is the System default: PortAudio's default device, except where the menus do not offer
    that one (``devices.default_index``).
    """
    import sounddevice as sd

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


def _extra_settings(sd: Any, index: str | int | None, kind: Literal["input", "output"]) -> Any:
    """Return the host API settings the stream needs: WASAPI converts the sample rate."""
    if not isinstance(index, int):
        return None
    api = sd.query_hostapis(sd.query_devices(index, kind)["hostapi"])["name"]
    # WASAPI's shared mode refuses any rate but the device's own unless it converts.
    return sd.WasapiSettings(auto_convert=True) if api == WASAPI else None


class DeviceOutput:
    """Plays the blocks passed to ``write`` on an output device.

    The first block opens the stream at the device's sample rate and fits it to the device's
    channels. A thread feeds the device by blocking writes, so the device's own buffer keeps playing
    while the rest of the program holds the interpreter; it covers a stall up to ``latency``.
    Playback starts once ``prefill_blocks`` blocks are queued and restarts after an underrun. Blocks
    are resampled to the device rate, with a drift controller holding the queue at the prefill depth
    so the producer's and the device's clocks may differ slightly.

    The thread measures the device's period, the frames it takes at once, in ``period_frames``. The
    queue and the device's buffer together have to hold one period and the flow's jitter, or
    playback stalls on every period (``queue_short``).

    With ``threaded=False`` nothing feeds the device: the caller pulls audio with ``render``.
    """

    def __init__(
        self,
        device: str | int | None = None,
        prefill_blocks: int = 4,
        backend: OutputBackend | None = None,
        latency: float | None = None,
        threaded: bool = True,
    ) -> None:
        if prefill_blocks <= 0:
            raise ValueError(f"prefill_blocks must be positive, got {prefill_blocks}")
        self._device = device
        self._latency = latency
        self._threaded = threaded
        self._prefill_blocks = prefill_blocks
        self._backend: OutputBackend = backend or SoundDeviceBackend()
        self._stream: OutputStream | None = None
        self._buffer: PullBuffer | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self.sample_rate = 0
        self.channels = 0
        self.late_writes = 0  # writes after which the device had run dry
        self.error: Exception | None = None  # what ended the feeding thread, if it failed
        self._periods: deque[int] = deque(maxlen=PERIOD_SAMPLES)
        self._device_frames = 0  # the device's own buffer

    @property
    def running(self) -> bool:
        return self._stream is not None

    @property
    def depth(self) -> int:
        """Frames queued for the device."""
        return self._buffer.depth if self._buffer is not None else 0

    @property
    def overruns(self) -> int:
        """Frames dropped because the queue was full."""
        return self._buffer.overruns if self._buffer is not None else 0

    @property
    def underruns(self) -> int:
        """Times playback restarted after the queue ran dry."""
        return self._buffer.restarts if self._buffer is not None else 0

    @property
    def queue_ms(self) -> float:
        """Milliseconds of audio queued for the device."""
        return self.depth * 1000 / self.sample_rate if self.sample_rate else 0.0

    @property
    def period_frames(self) -> int:
        """Frames the device takes at once, as measured; 0 until measured."""
        periods = list(self._periods)
        return int(statistics.median(periods)) if periods else 0

    @property
    def queue_short(self) -> bool:
        """Whether the prefill and the device buffer hold less than a period and the jitter: it stalls."""
        period = self.period_frames
        if not period or self._buffer is None:
            return False
        return self._buffer.target + self._device_frames < period + JITTER_SECONDS * self.sample_rate

    def write(self, block: AudioBlock) -> None:
        """Queue ``block`` for playback, opening the device on the first call."""
        if self._buffer is None:
            self._open(block)
        assert self._buffer is not None
        self._buffer.write(block)

    def render(self, frames: int) -> np.ndarray:
        """Return the next (``frames``, channels) of audio for the device; silence while not playing."""
        data = self._buffer.read(frames) if self._buffer is not None else None
        if data is None:
            return np.zeros((frames, self.channels), dtype=np.float32)
        return np.ascontiguousarray(data.T)

    def close(self) -> None:
        self._stop.set()
        thread, self._thread = self._thread, None
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2.0)
        stream, self._stream = self._stream, None
        self._buffer = None
        if stream is not None:
            stream.stop()
            stream.close()

    def _open(self, block: AudioBlock) -> None:
        rate, max_channels = self._backend.device_info(self._device)
        self.sample_rate = rate
        # A mono block plays on both speakers of a stereo device.
        self.channels = max(1, min(max(block.channels, 2), max_channels))
        frames = max(1, round(block.frames * rate / block.sample_rate))
        self._buffer = PullBuffer(rate, self.channels, frames, self._prefill_blocks)
        self._periods.clear()
        self._stream = self._backend.open(self._device, rate, self.channels, self._latency)
        self._device_frames = self._stream.buffer_frames
        self._stream.start()
        self._stop.clear()
        if self._threaded:
            self._thread = threading.Thread(
                target=self._feed, args=(self._stream,), name="audio-out", daemon=True
            )
            self._thread.start()

    def _feed(self, stream: OutputStream) -> None:
        try:
            size = stream.buffer_frames
            room: int | None = None  # the device's room when last looked at
            capacity = 0  # the most room seen: the device empty
            while not self._stop.is_set():
                available = stream.write_available
                capacity = max(capacity, available)
                if room is not None and available > room and (room < CHUNK_FRAMES or available < capacity):
                    # The device took this much at once, from full or leaving some: one period. When
                    # it took all it had, it may have had less than a period, which measures nothing.
                    self._periods.append(available - room)
                room = available
                buffer = self._buffer
                bridged = size - available > 2 * CHUNK_FRAMES
                late = buffer is not None and not buffer.ready(CHUNK_FRAMES) and bridged
                if available < CHUNK_FRAMES or late:
                    # No room yet, or the audio is late but the device still has some: wait rather than
                    # play silence. The thread waits here rather than in a blocking write, which would
                    # hide how much the device takes at once.
                    self._stop.wait(WAIT_SECONDS)
                    continue
                if stream.write(self.render(CHUNK_FRAMES)):
                    self.late_writes += 1
                room = stream.write_available
        except Exception as exc:
            self.error = exc


#: Called on the device's thread with (frames, channels) float32 and whether the device lost input.
InputCallback = Callable[[np.ndarray, bool], None]
#: The input channels to record: ``None`` all of them, a count the first ones, a sequence those
#: (counted from 0).
ChannelChoice = int | Sequence[int] | None
#: Seconds of audio the input queue holds while the flow runs behind.
QUEUE_SECONDS = 0.5
#: Fewest blocks the input queue holds, however long they are.
MIN_QUEUE_BLOCKS = 8
#: Seconds ``DeviceInput.read`` waits before it looks again whether the input was closed.
READ_POLL_SECONDS = 0.1


class InputStream(Protocol):
    def start(self) -> None: ...
    def stop(self) -> None: ...
    def close(self) -> None: ...

    @property
    def latency(self) -> float:
        """Seconds from the device's input to the callback, as the device reports them."""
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


class SoundDeviceInputBackend:
    """Input through PortAudio; ``sounddevice`` loads on first use."""

    def device_info(self, device: str | int | None) -> tuple[int, int]:
        import sounddevice as sd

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
        import sounddevice as sd

        def on_audio(indata: np.ndarray, frames: int, time: Any, status: Any) -> None:
            callback(indata, bool(status.input_overflow))

        index = _index(device, "input")
        with _PORTAUDIO:
            try:
                stream: InputStream = sd.InputStream(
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
        return stream


class DeviceInput:
    """Records blocks from an input device; ``read`` returns them in order.

    The device's clock paces the blocks. Its callback only copies each block into a queue that
    holds about ``QUEUE_SECONDS`` of audio, so it never waits on the rest of the program. A block
    that finds the queue full is lost and counted in ``lost``; ``overflows`` counts the times the
    device itself lost input because the program held the interpreter too long.

    ``sample_rate`` is the device's own when ``None``. ``channels`` (a ``ChannelChoice``) is all
    of the device's when ``None``; a count more than the device has records all of them. Named
    channels are recorded in the order given: the device opens up to the highest, and the callback
    keeps those named.
    """

    def __init__(
        self,
        device: str | int | None = None,
        sample_rate: int | None = None,
        channels: ChannelChoice = None,
        block_size: int = 256,
        backend: InputBackend | None = None,
    ) -> None:
        if block_size <= 0:
            raise ValueError(f"block_size must be positive, got {block_size}")
        self._device = device
        self._requested_rate = sample_rate
        self._requested_channels = channels
        self.block_size = block_size
        self._backend: InputBackend = backend or SoundDeviceInputBackend()
        self._stream: InputStream | None = None
        self._queue: queue.Queue[np.ndarray] = queue.Queue()
        self._closed = threading.Event()
        self.sample_rate = 0
        self.channels = 0  # channels of each block
        self.device_channels = 0  # channels the device delivers
        self.selected: tuple[int, ...] | None = None  # the channels kept, when not the first ones
        self._keep: slice | list[int] | None = None
        self.block_frames = 0  # frames of the last block the device delivered
        self.lost = 0
        self.overflows = 0

    @property
    def running(self) -> bool:
        return self._stream is not None

    @property
    def latency(self) -> float:
        """Seconds from the device's input to the callback; 0 while closed."""
        return float(self._stream.latency) if self._stream is not None else 0.0

    def open(self) -> None:
        """Open and start the device.

        Raises:
            Refusal: Channels named that the device does not have.
            Exception: Whatever the sound system raises for a missing or busy device.
        """
        rate, max_channels = self._backend.device_info(self._device)
        self.sample_rate = self._requested_rate or rate
        self.device_channels = max_channels
        opened = self._choose_channels(max_channels)
        blocks = max(MIN_QUEUE_BLOCKS, math.ceil(QUEUE_SECONDS * self.sample_rate / self.block_size))
        self._queue = queue.Queue(maxsize=blocks)
        self._closed.clear()
        self.lost = self.overflows = self.block_frames = 0
        stream = self._backend.open(self._device, self.sample_rate, opened, self.block_size, self._on_audio)
        self._stream = stream
        stream.start()

    def _choose_channels(self, max_channels: int) -> int:
        """Set the channels of each block from the choice; return how many the device opens with."""
        choice = self._requested_channels
        if choice is None or isinstance(choice, int):
            self.channels = max(1, min(choice or max_channels, max_channels))
            self.selected, self._keep = None, None
            return self.channels
        wanted = tuple(choice)
        if not wanted or min(wanted) < 0:
            raise Refusal(f"Cannot record channels {channel_text(wanted)}: channels count from 1.")
        if max(wanted) >= max_channels:
            raise Refusal(
                f"Cannot record channels {channel_text(wanted)}: the device has {max_channels} input "
                f"channel{'s' if max_channels != 1 else ''}."
            )
        self.channels = len(wanted)
        if wanted == tuple(range(len(wanted))):  # the first ones: what the device opens with
            self.selected, self._keep = None, None
            return self.channels
        self.selected = wanted
        consecutive = wanted == tuple(range(wanted[0], wanted[0] + len(wanted)))
        self._keep = slice(wanted[0], wanted[-1] + 1) if consecutive else list(wanted)
        return max(wanted) + 1

    def read(self) -> AudioBlock | None:
        """Wait for the next block; ``None`` once the input is closed."""
        while not self._closed.is_set():
            try:
                data = self._queue.get(timeout=READ_POLL_SECONDS)
            except queue.Empty:
                continue
            return AudioBlock(data, self.sample_rate)
        return None

    def close(self) -> None:
        self._closed.set()
        stream, self._stream = self._stream, None
        if stream is not None:
            stream.stop()
            stream.close()

    def _on_audio(self, data: np.ndarray, overflowed: bool) -> None:
        # Runs on the device's thread at every block: a copy and a put, nothing that can wait.
        if overflowed:
            self.overflows += 1
        self.block_frames = data.shape[0]
        planar = data.T if self._keep is None else data.T[self._keep]
        try:
            self._queue.put_nowait(planar.copy(order="C"))
        except queue.Full:
            self.lost += 1


def channel_text(channels: Sequence[int]) -> str:
    """Write channels counted from 0 as the user counts them, from 1: ``(3, 4, 5)`` is ``4–6``."""
    runs: list[list[int]] = []
    for number in (c + 1 for c in channels):
        if runs and number == runs[-1][-1] + 1:
            runs[-1].append(number)
        else:
            runs.append([number])
    return ", ".join(str(run[0]) if len(run) == 1 else f"{run[0]}–{run[-1]}" for run in runs)


def input_channel_count(device: str | None) -> int:
    """Return the channels the input entry ``device`` delivers (``None``: System default); 0 if unknown."""
    entries, default = current_entries("input")
    entry = default if device is None or device == DEFAULT_DEVICE else find(device, entries)
    if entry is None:
        return 0
    return entry.channels if entry.channels > 0 else entry.reported
