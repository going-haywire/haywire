"""Playing AudioBlocks on a sound device, and taking them from one.

The devices are reached through this computer's sound system (``sound_system``): JACK on Linux,
PortAudio on macOS and Windows.
"""

from __future__ import annotations

import math
import queue
import statistics
import sys
import threading
import time
from collections import deque
from collections.abc import Sequence
from typing import Any

import numpy as np

from haybale_audio.dsp.buffer import PullBuffer
from haybale_audio.io.devices import Kind, find, label
from haybale_audio.io.sound_system import sound_system
from haybale_audio.io.streams import InputBackend, InputStream, OutputBackend, OutputStream
from haybale_audio.value import AudioBlock
from haywire.api import Refusal

#: Frames written to the device at a time.
CHUNK_FRAMES = 256
#: Seconds the feeding thread sleeps while it waits for room on the device, or for audio the device
#: buffer can still bridge.
WAIT_SECONDS = 0.002
#: Device periods the measured period is the median of.
PERIOD_SAMPLES = 32
#: Seconds of the flow's jitter the queue covers beyond one device period (spikes S2b, S7).
JITTER_SECONDS = 0.020
#: Seconds a running device may deliver, or take, no audio before it is reported silent.
NO_AUDIO_SECONDS = 2.0

#: The Device setting's entry for the device the sound system chooses.
DEFAULT_DEVICE = "System default"


def device_options(kind: Kind, current: str | None = None) -> dict[str, str]:
    """Return the Device menu: each entry's name, the value saved, with what it delivers as its label.

    The first entry is ``DEFAULT_DEVICE``. Only the entries that work on this system are listed;
    ``current``, a saved name no longer listed, stays in the menu marked as such. Only
    ``DEFAULT_DEVICE`` (and ``current``) without a sound system.
    """
    entries, default = sound_system().entries(kind)
    options = {DEFAULT_DEVICE: _default_label(default, kind)}
    for entry in entries:
        if entry.offered and entry.name not in options:
            options[entry.name] = label(entry, kind, sys.platform)
    if current and current not in options:
        options[current] = f"{current} (not listed: may not work)"
    return options


def refreshed_device_options(kind: Kind, current: str | None = None) -> dict[str, str]:
    """Read the sound devices again (see ``refresh_devices``), then return ``device_options``."""
    refresh_devices()
    return device_options(kind, current)


def _default_label(default: Any, kind: Kind) -> str:
    if default is None:
        return DEFAULT_DEVICE
    return label(default, kind, sys.platform).replace(default.name, DEFAULT_DEVICE, 1)


def refresh_devices() -> bool:
    """Read the sound devices again; return whether the menus now list them as they are.

    Through JACK the list is always current. PortAudio reads its list once, when it starts, so a
    device plugged in later is missing until it restarts, which it can only while no stream is open.
    """
    return sound_system().refresh()


def _device_text(kind: Kind, device: str | int | None) -> str:
    return f"the default {kind} device" if device is None else f"the {kind} device '{device}'"


def _silence_advice(kind: Kind) -> str:
    """Say what to try for a ``kind`` device that runs but delivers or takes no audio."""
    if sys.platform.startswith("linux"):
        node = "source" if kind == "input" else "sink"
        return (
            "Is it plugged in? PipeWire sometimes leaves a USB device silent after it is plugged in "
            f"again: suspend and resume it (pactl suspend-{node} <name> 1, then 0; pactl list "
            f"{node}s short names it), or switch the card's profile off and on again (pavucontrol, "
            "Configuration)."
        )
    return "Is it plugged in, and not taken by another program?"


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
    playback stalls on every period (``queue_short``). A device that takes no audio for
    ``NO_AUDIO_SECONDS``, or that the sound system ends, ends the thread with a ``Refusal`` in
    ``error``.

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
        self._backend: OutputBackend = backend or sound_system().output_backend()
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
            taken_at = time.monotonic()  # when the device last took audio
            while not self._stop.is_set():
                if stream.failure is not None:
                    what = _device_text("output", self._device)
                    raise Refusal(f"Playing on {what} ended: {stream.failure}.")
                available = stream.write_available
                capacity = max(capacity, available)
                if room is not None and available > room:
                    taken_at = time.monotonic()
                    if room < CHUNK_FRAMES or available < capacity:
                        # The device took this much at once, from full or leaving some: one period.
                        # When it took all it had, it may have had less than a period, which measures
                        # nothing.
                        self._periods.append(available - room)
                room = available
                buffer = self._buffer
                bridged = size - available > 2 * CHUNK_FRAMES
                late = buffer is not None and not buffer.ready(CHUNK_FRAMES) and bridged
                if available < CHUNK_FRAMES or late:
                    # No room yet, or the audio is late but the device still has some: wait rather than
                    # play silence. The thread waits here rather than in a blocking write, which would
                    # hide how much the device takes at once.
                    if available < CHUNK_FRAMES and time.monotonic() - taken_at > NO_AUDIO_SECONDS:
                        what = _device_text("output", self._device)
                        advice = _silence_advice("output")
                        raise Refusal(f"{what[0].upper()}{what[1:]} takes no audio. {advice}")
                    self._stop.wait(WAIT_SECONDS)
                    continue
                # The device running dry is late only while audio plays: before the prefill is queued, and
                # after a stall, it plays silence on purpose (a stall counts in ``underruns``).
                if stream.write(self.render(CHUNK_FRAMES)) and buffer is not None and buffer.playing:
                    self.late_writes += 1
                room = stream.write_available
        except Exception as exc:
            self.error = exc


#: The input channels to record: ``None`` all of them, a count the first ones, a sequence those
#: (counted from 0).
ChannelChoice = int | Sequence[int] | None
#: Seconds of audio the input queue holds while the flow runs behind.
QUEUE_SECONDS = 0.5
#: Fewest blocks the input queue holds, however long they are.
MIN_QUEUE_BLOCKS = 8
#: Seconds ``DeviceInput.read`` waits before it looks again whether the input was closed.
READ_POLL_SECONDS = 0.1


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
        self._backend: InputBackend = backend or sound_system().input_backend()
        self._stream: InputStream | None = None
        self._queue: queue.Queue[np.ndarray] = queue.Queue()
        self._closed = threading.Event()
        self._audio_at = 0.0  # when the last block was read, or the device opened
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
        self._audio_at = time.monotonic()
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
        """Wait for the next block; ``None`` once the input is closed.

        Raises:
            Refusal: The sound system ended the stream, or the device delivered nothing for
                ``NO_AUDIO_SECONDS``.
        """
        while not self._closed.is_set():
            stream = self._stream
            if stream is not None and stream.failure is not None:
                what = _device_text("input", self._device)
                raise Refusal(f"Recording from {what} ended: {stream.failure}.")
            try:
                data = self._queue.get(timeout=READ_POLL_SECONDS)
            except queue.Empty:
                if stream is not None and time.monotonic() - self._audio_at > NO_AUDIO_SECONDS:
                    raise Refusal(
                        f"No audio from {_device_text('input', self._device)} for {NO_AUDIO_SECONDS:g} s. "
                        f"{_silence_advice('input')}"
                    ) from None
                continue
            self._audio_at = time.monotonic()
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
    entries, default = sound_system().entries("input")
    entry = default if device is None or device == DEFAULT_DEVICE else find(device, entries)
    if entry is None:
        return 0
    return entry.channels if entry.channels > 0 else entry.reported
