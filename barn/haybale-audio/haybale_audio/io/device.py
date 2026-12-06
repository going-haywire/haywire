"""Playing AudioBlocks on a sound device, and taking them from one, through the device's Line.

The devices are reached through this computer's sound system (``sound_system``): JACK on Linux,
PortAudio on macOS and Windows. Every stream is a Line (``haybale_audio.io.lines``), shared by
everything that uses the device; ``DeviceOutput`` and ``DeviceInput`` are one user's side of it.
"""

from __future__ import annotations

import logging
import math
import queue
import sys
import threading
import time
from collections import deque
from collections.abc import Callable, Sequence
from typing import Any

import numpy as np

from haybale_audio.dsp.buffer import PullBuffer
from haybale_audio.dsp.reblock import Reblocker
from haybale_audio.dsp.resample import StreamResampler
from haybale_audio.io.devices import Kind, find, label
from haybale_audio.io.lines import (
    LINE_BLOCK,
    DeviceAbsent,
    InputLine,
    Lines,
    OutputLine,
)
from haybale_audio.io.rt_streams import RING_SECONDS
from haybale_audio.io.sound_system import sound_system
from haybale_audio.io.streams import InputBackend, OutputBackend
from haybale_audio.value import AudioBlock
from haywire.api import Refusal

logger = logging.getLogger(__name__)

#: Seconds of the flow's jitter the queue covers beyond one device period (spikes S2b, S7).
JITTER_SECONDS = 0.020
#: Seconds between a waiting user's tries to take its Line when nothing changed meanwhile.
RETRY_SECONDS = 2.0
#: Fewest seconds an output queue may run above its prefill before the oldest audio is dropped:
#: the drift controller takes back less, slowly; more is a burst it would play late for minutes.
MIN_AHEAD_SECONDS = 0.05
#: Fewest seconds between two tries, however often the devices change: a device that opens and
#: fails again at once is not opened in a loop.
MIN_RETRY_SECONDS = 0.25

#: The Device setting's entry for the device the sound system chooses.
DEFAULT_DEVICE = "System default"

#: Returns the device a user opens now: a name, an index, or ``None`` for the default.
#: Raises ``DeviceAbsent`` while the device is not there, ``Refusal`` for one that cannot be.
Resolve = Callable[[], str | int | None]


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


def own_lines(
    output_backend: OutputBackend | None = None,
    input_backend: InputBackend | None = None,
    threaded: bool = True,
) -> Lines:
    """Lines of one user alone, with no grace period: a device used outside an app (a test, a script)."""
    return Lines(
        lambda: output_backend or sound_system().output_backend(),
        lambda: input_backend or sound_system().input_backend(),
        threaded=threaded,
    )


class _Retry:
    """When a waiting user tries its Line again: on a new ``Lines.generation``, or each ``RETRY_SECONDS``.

    Never twice within ``MIN_RETRY_SECONDS``; the first try is due at once.
    """

    def __init__(self) -> None:
        self._at = 0.0
        self._generation: int | None = None

    def reset(self) -> None:
        self._generation = None

    @property
    def first(self) -> bool:
        return self._generation is None

    def due(self, lines: Lines) -> bool:
        if self._generation is None:
            return True
        waited = time.monotonic() - self._at
        if lines.generation != self._generation:
            return waited >= MIN_RETRY_SECONDS
        return waited >= RETRY_SECONDS

    def tried(self, lines: Lines) -> None:
        self._at = time.monotonic()
        self._generation = lines.generation


class DeviceOutput:
    """Plays the blocks passed to ``write`` on an output device, through the device's Line.

    The first block takes the Line, which plays at the device's rate on all of its channels; the
    block is fitted to the device's channels (a mono block plays on both speakers of a stereo
    device, a stereo one on the first two of eight). Playback starts once ``prefill_blocks`` blocks
    are queued and restarts after an underrun. Blocks are resampled to the device rate, with a
    drift controller holding the queue at the prefill depth, so the producer's and the device's
    clocks may differ slightly. A burst that puts the queue more than the prefill (at least
    ``MIN_AHEAD_SECONDS``) above it, as when the input catches up after the program held the
    interpreter, drops the oldest audio down to the prefill, counted in ``overruns``: playback
    skips once, rather than playing late from then on. Every user of the Line has its own queue;
    the Line plays their sum.

    While the device is not there (not plugged in, or its Line closed when it went away), the
    blocks are dropped and counted in ``dropped``, ``waiting`` says why, and the next ``write`` after
    a change of the devices (or every ``RETRY_SECONDS``) takes the Line again.

    Args:
        device: The device to open when ``resolve`` is not given: a name, an index, ``None`` the
            default.
        prefill_blocks: Blocks queued before playback starts.
        backend: The backend of a Line of this user alone (``own_lines``), when ``lines`` is not given.
        latency: The device buffer in seconds when this user opens the Line; ``None`` the device's
            default.
        threaded: Whether a Line of this user alone feeds the device; ``False``: the caller pulls
            audio with ``render``.
        lines: The Lines to take the device's from: the app's, shared with every other user.
        resolve: Returns the device to open now (``Resolve``).
    """

    def __init__(
        self,
        device: str | int | None = None,
        prefill_blocks: int = 4,
        backend: OutputBackend | None = None,
        latency: float | None = None,
        threaded: bool = True,
        *,
        lines: Lines | None = None,
        resolve: Resolve | None = None,
    ) -> None:
        if prefill_blocks <= 0:
            raise ValueError(f"prefill_blocks must be positive, got {prefill_blocks}")
        self._device = device
        self._resolve: Resolve = resolve or (lambda: device)
        self._latency = latency
        self._prefill_blocks = prefill_blocks
        self._lines = lines or own_lines(output_backend=backend, threaded=threaded)
        self._line: OutputLine | None = None
        self._buffer: PullBuffer | None = None
        self._retry = _Retry()
        self._late_base = 0
        self.sample_rate = 0
        self.channels = 0
        self.dropped = 0
        """Blocks dropped while the device was not there."""
        self.waiting: str | None = None
        """Why the device is not there now, while blocks are dropped; ``None`` while it plays."""

    @property
    def running(self) -> bool:
        return self._line is not None

    @property
    def line(self) -> OutputLine | None:
        return self._line

    @property
    def depth(self) -> int:
        """Frames queued for the device."""
        return self._buffer.depth if self._buffer is not None else 0

    @property
    def overruns(self) -> int:
        """Frames dropped because the queue was full or ran too far ahead of the prefill."""
        buffer = self._buffer
        return buffer.overruns + buffer.trimmed if buffer is not None else 0

    @property
    def underruns(self) -> int:
        """Times playback restarted after the queue ran dry."""
        return self._buffer.restarts if self._buffer is not None else 0

    @property
    def late_writes(self) -> int:
        """Writes after which the device had run dry while audio played, since this user took the Line."""
        return self._line.late_writes - self._late_base if self._line is not None else 0

    @property
    def c_callback(self) -> bool | None:
        """Whether a C callback feeds the device rather than Python; ``None`` while not playing."""
        return self._line.c_callback if self._line is not None else None

    @property
    def queue_ms(self) -> float:
        """Milliseconds of audio queued for the device."""
        return self.depth * 1000 / self.sample_rate if self.sample_rate else 0.0

    @property
    def period_frames(self) -> int:
        """Frames the device takes at once, as measured; 0 until measured."""
        return self._line.period_frames if self._line is not None else 0

    @property
    def queue_short(self) -> bool:
        """Whether the prefill and the device buffer hold less than a period and the jitter: it stalls."""
        line, buffer = self._line, self._buffer
        period = self.period_frames
        if not period or line is None or buffer is None:
            return False
        return buffer.target + line.device_frames < period + JITTER_SECONDS * self.sample_rate

    def write(self, block: AudioBlock) -> None:
        """Queue ``block`` for playback, taking the device's Line on the first call.

        Raises:
            Refusal: The first try finds the device cannot be used (not added, or it does not open).
        """
        line = self._line
        if line is not None and line.closed:
            self._detach(line.lost_text)
        if self._line is None and not self._attach(block):
            self.dropped += 1
            return
        assert self._buffer is not None
        self._buffer.write(block)

    def pull(self, frames: int) -> np.ndarray | None:
        """The next (channels, ``frames``) of this user's audio, ``None`` for none (``OutputUser``)."""
        buffer = self._buffer
        return buffer.read(frames) if buffer is not None else None

    def late(self, frames: int) -> bool:
        """Whether this user plays and its next ``frames`` are not queued yet (``OutputUser``).

        A user that does not play (before its prefill, after its queue ran dry) is not late: the
        Line must not wait for it while another user plays.
        """
        buffer = self._buffer
        return buffer is not None and buffer.playing and not buffer.ready(frames)

    @property
    def playing(self) -> bool:
        buffer = self._buffer
        return buffer is not None and buffer.playing

    def render(self, frames: int) -> np.ndarray:
        """Return the next (``frames``, channels) of this user's audio; silence while not playing."""
        data = self.pull(frames)
        if data is None:
            return np.zeros((frames, max(1, self.channels)), dtype=np.float32)
        return np.ascontiguousarray(data.T)

    def close(self) -> None:
        """Give the Line back; the next ``write`` takes it again."""
        line, self._line = self._line, None
        self._buffer = None
        self._retry.reset()
        self.waiting = None
        if line is not None:
            line.remove_user(self)

    def _attach(self, block: AudioBlock) -> bool:
        """Take the Line; return whether this user plays on it now.

        Raises:
            Refusal: On the first try only: the device cannot be used.
        """
        if not self._retry.due(self._lines):
            return False
        first = self._retry.first
        self._retry.tried(self._lines)
        try:
            line = self._lines.take_output(self._resolve(), self, self._latency)
        except DeviceAbsent as exc:
            self.waiting = exc.message
            return False
        except Refusal as exc:
            if first:
                raise
            self.waiting = exc.message
            return False
        rate = line.sample_rate
        self.sample_rate = rate
        self.channels = max(1, min(max(block.channels, 2), line.channels))
        frames = max(1, round(block.frames * rate / block.sample_rate))
        self._late_base = line.late_writes
        ahead = max(frames * self._prefill_blocks, round(MIN_AHEAD_SECONDS * rate))
        self._buffer = PullBuffer(rate, self.channels, frames, self._prefill_blocks, max_ahead=ahead)
        self._line = line
        self.waiting = None
        return True

    def _detach(self, reason: str) -> None:
        line, self._line = self._line, None
        self._buffer = None
        self.waiting = reason
        if line is not None:
            line.remove_user(self)


#: The input channels to record: ``None`` all of them, a count the first ones, a sequence those
#: (counted from 0).
ChannelChoice = int | Sequence[int] | None
#: Seconds of audio each user's input queue holds while the flow runs behind: as much as the C
#: callback's ring, which the reader hands on at once after the program held the interpreter.
QUEUE_SECONDS = RING_SECONDS
#: Fewest blocks an input queue holds, however long they are.
MIN_QUEUE_BLOCKS = 8
#: Seconds ``DeviceInput.read`` waits before it looks again whether the input was closed.
READ_POLL_SECONDS = 0.1


class DeviceInput:
    """Records blocks from an input device through the device's Line; ``read`` returns them in order.

    The device's clock paces the blocks. The Line's callback puts each block in this user's queue,
    which holds about ``QUEUE_SECONDS`` of audio; a block that finds it full is lost and counted
    in ``lost``. ``overflows`` counts the times the device itself lost input because the program
    held the interpreter too long, and ``missed_frames`` the input it never delivered, by its
    clock. ``read`` picks the channels, converts the rate and cuts the blocks to ``block_size``,
    on the reading thread.

    ``sample_rate`` is the device's own when ``None``; another is converted. ``channels`` (a
    ``ChannelChoice``) is all of the device's when ``None``; a count more than the device has
    records all of them. Named channels are recorded in the order given.

    While the device is not there (not plugged in, or its Line closed when it went away), ``read``
    waits, ``waiting`` says why and ``on_wait`` is told; it takes the Line again after a change of
    the devices, or every ``RETRY_SECONDS``.

    Args:
        device: The device to open when ``resolve`` is not given: a name, an index, ``None`` the
            default.
        sample_rate: The rate of the blocks; ``None`` the device's.
        channels: The channels to record (``ChannelChoice``).
        block_size: Frames of each block.
        backend: The backend of a Line of this user alone (``own_lines``), when ``lines`` is not given.
        lines: The Lines to take the device's from: the app's, shared with every other user.
        resolve: Returns the device to open now (``Resolve``).
        on_wait: Called with the reason, on the reading thread, when the device goes away.
    """

    def __init__(
        self,
        device: str | int | None = None,
        sample_rate: int | None = None,
        channels: ChannelChoice = None,
        block_size: int = 256,
        backend: InputBackend | None = None,
        *,
        lines: Lines | None = None,
        resolve: Resolve | None = None,
        on_wait: Callable[[str], None] | None = None,
    ) -> None:
        if block_size <= 0:
            raise ValueError(f"block_size must be positive, got {block_size}")
        self._device = device
        self._resolve: Resolve = resolve or (lambda: device)
        self._requested_rate = sample_rate
        self._requested_channels = channels
        self.block_size = block_size
        self._lines = lines or own_lines(input_backend=backend)
        self._on_wait = on_wait
        self._line: InputLine | None = None
        self._queue: queue.Queue[np.ndarray] = queue.Queue(maxsize=MIN_QUEUE_BLOCKS)
        self._pending: deque[AudioBlock] = deque()
        self._reblocker = Reblocker(block_size)
        self._resampler: StreamResampler | None = None
        self._retry = _Retry()
        self._closed = threading.Event()
        self._overflow_base = 0
        self._missed_base = 0
        self.sample_rate = 0
        self.channels = 0  # channels of each block
        self.device_channels = 0  # channels the device delivers
        self.selected: tuple[int, ...] | None = None  # the channels kept, when not the first ones
        self._keep: slice | list[int] | None = None
        self.lost = 0
        self.waiting: str | None = None
        """Why the device is not there now, while ``read`` waits; ``None`` while it records."""

    @property
    def running(self) -> bool:
        return self._line is not None

    @property
    def line(self) -> InputLine | None:
        return self._line

    @property
    def latency(self) -> float:
        """Seconds from the device's input to the callback; 0 while not recording."""
        return self._line.latency if self._line is not None else 0.0

    @property
    def block_frames(self) -> int:
        """Frames of the last block the device delivered."""
        return self._line.block_frames if self._line is not None else 0

    @property
    def c_callback(self) -> bool | None:
        """Whether the device's callback is C's rather than Python's; ``None`` while not recording."""
        return self._line.c_callback if self._line is not None else None

    @property
    def overflows(self) -> int:
        return self._line.overflows - self._overflow_base if self._line is not None else 0

    @property
    def missed_frames(self) -> int:
        """Input frames the device never delivered since this user took its Line, at its rate."""
        return self._line.missed_frames - self._missed_base if self._line is not None else 0

    @property
    def missed_seconds(self) -> float:
        """``missed_frames`` in seconds; 0 while not recording."""
        line = self._line
        return self.missed_frames / line.sample_rate if line is not None and line.sample_rate else 0.0

    def open(self) -> None:
        """Take the device's Line, or wait for the device when it is not there (``waiting``).

        Raises:
            Refusal: The device cannot be used (not added, it does not open, or channels named that
                it does not have).
        """
        self._closed.clear()
        self.lost = 0
        self._retry.reset()
        self._attach()

    def read(self) -> AudioBlock | None:
        """Wait for the next block; ``None`` once the input is closed."""
        while not self._closed.is_set():
            if self._pending:
                return self._pending.popleft()
            line = self._line
            if line is None:
                if not (self._retry.due(self._lines) and self._attach()):
                    self._closed.wait(READ_POLL_SECONDS)
                continue
            if line.closed:
                self._detach(line.lost_text)
                continue
            try:
                data = self._queue.get(timeout=READ_POLL_SECONDS)
            except queue.Empty:
                continue
            self._convert(data, line.sample_rate)
        return None

    def put(self, data: np.ndarray) -> None:
        """Queue one block of the Line (``InputUser``): on the device's thread, never waiting."""
        try:
            self._queue.put_nowait(data)
        except queue.Full:
            self.lost += 1

    def close(self) -> None:
        self._closed.set()
        line, self._line = self._line, None
        if line is not None:
            line.remove_user(self)

    def _attach(self) -> bool:
        """Take the Line; return whether this user records from it now.

        Raises:
            Refusal: On the first try only: the device cannot be used.
        """
        first = self._retry.first
        self._retry.tried(self._lines)
        line: InputLine | None = None
        try:
            line = self._lines.take_input(self._resolve(), self)
            self._choose_channels(line.channels)
        except DeviceAbsent as exc:
            self._wait(exc.message)
            return False
        except Refusal as exc:
            if line is not None:
                line.remove_user(self)
            if first:
                raise
            self._wait(exc.message)
            return False
        self.device_channels = line.channels
        self.sample_rate = self._requested_rate or line.sample_rate
        self._resampler = StreamResampler(self.sample_rate) if self.sample_rate != line.sample_rate else None
        self._reblocker.reset()
        self._queue.maxsize = max(MIN_QUEUE_BLOCKS, math.ceil(QUEUE_SECONDS * line.sample_rate / LINE_BLOCK))
        self._overflow_base = line.overflows
        self._missed_base = line.missed_frames
        self._line = line
        self.waiting = None
        return True

    def _detach(self, reason: str) -> None:
        line, self._line = self._line, None
        if line is not None:
            line.remove_user(self)
        self._pending.clear()
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break
        self._wait(reason)

    def _wait(self, reason: str) -> None:
        changed = reason != self.waiting
        self.waiting = reason
        if changed and self._on_wait is not None:
            self._on_wait(reason)

    def _convert(self, data: np.ndarray, rate: int) -> None:
        """Turn one block of the Line into this user's blocks: its channels, its rate, its size."""
        planar = data if self._keep is None else data[self._keep]
        block: AudioBlock | None = AudioBlock(np.ascontiguousarray(planar), rate)
        if self._resampler is not None and block is not None:
            block = self._resampler.process(block)
        if block is not None:
            self._pending.extend(self._reblocker.push(block))

    def _choose_channels(self, max_channels: int) -> None:
        """Set the channels of each block from the choice, of the ``max_channels`` the device has.

        Raises:
            Refusal: Channels named that the device does not have.
        """
        choice = self._requested_channels
        if choice is None or isinstance(choice, int):
            self.channels = max(1, min(choice or max_channels, max_channels))
            self.selected = None
            self._keep = None if self.channels == max_channels else slice(0, self.channels)
            return
        wanted = tuple(choice)
        if not wanted or min(wanted) < 0:
            raise Refusal(f"Cannot record channels {channel_text(wanted)}: channels count from 1.")
        if max(wanted) >= max_channels:
            raise Refusal(
                f"Cannot record channels {channel_text(wanted)}: the device has {max_channels} input "
                f"channel{'s' if max_channels != 1 else ''}."
            )
        self.channels = len(wanted)
        if wanted == tuple(range(len(wanted))):  # the first ones
            self.selected = None
            self._keep = None if self.channels == max_channels else slice(0, self.channels)
            return
        self.selected = wanted
        consecutive = wanted == tuple(range(wanted[0], wanted[0] + len(wanted)))
        self._keep = slice(wanted[0], wanted[-1] + 1) if consecutive else list(wanted)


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
