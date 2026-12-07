"""Audio callbacks in C (``haywire-audiocore``): no Python, and so no GIL, on the device's thread.

Input (``RtInput``): the device's callback is the library's ``rt_pa_input_callback``: it only
copies each period into a lock-free ring and counts. A reader thread of the stream drains the ring
every ``READ_SECONDS`` and hands each block of ``LINE_BLOCK`` frames to the ``InputCallback``, as
the device's thread did before. While the rest of the program holds the interpreter, the device
keeps recording into the ring; a hold longer than the ring (``RING_SECONDS``) loses the frames that
found it full, which the ring counts and the callback is told as ``missed``.

Output (``RtOutput``): the Line's thread writes into a ring the size of the Device Buffer, and
``rt_pa_output_callback`` plays from it, zeros for what it lacks. While the program holds the
interpreter, the device plays what the ring holds.

``rt_library`` loads the library once: where the package is missing, its library does not load or
its ABI is one this module does not know, it returns ``None`` and the sound systems run their
Python callbacks, as before (it logs which path the process runs, once, at INFO).
"""

from __future__ import annotations

import functools
import logging
import threading
from dataclasses import dataclass
from importlib.metadata import version
from typing import Any

import cffi
import numpy as np

from haybale_audio.io.streams import InputCallback

logger = logging.getLogger(__name__)

#: The ABI versions of haywire-audiocore's library this module knows (``rt_abi_version``).
KNOWN_ABI_VERSIONS = (1,)
#: Seconds of input the ring holds while the program holds the interpreter (plan K-a): every hold
#: the soak measured but a torch import.
RING_SECONDS = 2.0
#: Blocks the reader moves out of the ring at a time; it loops until the ring is empty.
READ_BLOCKS = 32
#: Frames of each period an output asks the device for: the input's ``LINE_BLOCK``, so both
#: directions of one device ask Core Audio for the same buffer size.
OUTPUT_BLOCK = 256
#: Device periods an output's ring holds at least: one playing, one being written.
OUTPUT_MIN_PERIODS = 2


def read_seconds(sample_rate: int, block_frames: int) -> float:
    """Return how long the reader sleeps between looks at the ring: half a block.

    Example:
        >>> round(read_seconds(48000, 256) * 1000, 2)
        2.67
    """
    return block_frames / 2 / sample_rate


@dataclass(frozen=True)
class RtLibrary:
    """haywire-audiocore's library, loaded: its cffi ``ffi`` and ``lib``."""

    ffi: Any
    lib: Any
    version: str


@functools.cache
def rt_library() -> RtLibrary | None:
    """Return haywire-audiocore's library; ``None`` where it is missing or unknown.

    Loaded once per process (``functools.cache``): the library is one per process, and a hot
    reload of this module loads it again, which ``dlopen`` answers with the same library.
    """
    try:
        import haywire_audiocore  # optional: only where it has a wheel (haybale-audio's markers)

        ffi = cffi.FFI()
        ffi.cdef(haywire_audiocore.CDEF)
        lib = ffi.dlopen(haywire_audiocore.library_path())
        abi = int(lib.rt_abi_version())
        if abi not in KNOWN_ABI_VERSIONS:
            logger.info(
                "Audio runs Python callbacks: haywire-audiocore's ABI %s is not one of %s",
                abi,
                KNOWN_ABI_VERSIONS,
            )
            return None
        loaded = RtLibrary(ffi, lib, version("haywire-audiocore"))
    except (ImportError, OSError) as exc:
        logger.info("Audio runs Python callbacks: haywire-audiocore did not load (%s)", exc)
        return None
    logger.info("Audio runs C callbacks (haywire-audiocore %s)", loaded.version)
    return loaded


@dataclass(frozen=True)
class RtCounts:
    """What a stream's C callback counted since the stream opened (``rt_counters``)."""

    frames_delivered: int = 0
    ring_dropped_frames: int = 0
    adc_missed_frames: int = 0
    overflows: int = 0
    callbacks: int = 0
    cb_max_ns: int = 0
    cb_gap_max_ns: int = 0
    ring_high_water: int = 0
    period_frames: int = 0


class _RtStream:
    """A stream of haywire-audiocore's: its pointer, its counters, the lock every call into it takes."""

    def __init__(self, rt: RtLibrary, stream: Any) -> None:
        self._rt = rt
        self._ptr = stream
        self._lock = threading.Lock()
        """Held for every call into the stream: the library takes one Python thread at a time."""
        self._counters = rt.ffi.new("rt_counters *")
        self._totals = RtCounts()
        """The counters as last read, with the maxima since the last ``counts``."""

    def _open_portaudio(
        self,
        sd: Any,
        kind: str,
        callback_name: str,
        device: str | int | None,
        sample_rate: int,
        channels: int,
        block_frames: int,
        latency: float | str,
        extra_settings: Any,
    ) -> Any:
        """Open PortAudio's stream on the library's callback ``callback_name``; free the ring if it fails."""
        rt = self._rt
        try:
            # sounddevice's base stream takes a C callback and its user data as they are: PortAudio
            # calls the library's callback with the ring, and no Python runs on its thread.
            return sd._StreamBase(
                kind=kind,
                samplerate=sample_rate,
                blocksize=block_frames,
                device=device,
                channels=channels,
                dtype="float32",
                latency=latency,
                extra_settings=extra_settings,
                callback=rt.ffi.addressof(rt.lib, callback_name),
                userdata=sd._ffi.cast("void *", int(rt.ffi.cast("uintptr_t", self._ptr))),
            )
        except BaseException:
            self._free()
            raise

    @property
    def delivered(self) -> int:
        """Frames the device delivered (input) or took (output) since the stream opened, counted in C."""
        return self._poll().frames_delivered

    def counts(self) -> RtCounts:
        """Return the C callback's counters, the three maxima since the last call (the soak's probe)."""
        totals = self._poll()
        with self._lock:
            self._totals = RtCounts(
                **{**totals.__dict__, "cb_max_ns": 0, "cb_gap_max_ns": 0, "ring_high_water": 0}
            )
        return totals

    def _poll(self) -> RtCounts:
        """Read the counters, keeping the maxima until ``counts`` takes them."""
        with self._lock:
            ptr, last = self._ptr, self._totals
            if ptr is None:
                return last
            out = self._counters
            self._rt.lib.rt_stream_counters(ptr, out)
            self._totals = RtCounts(
                frames_delivered=int(out.frames_delivered),
                ring_dropped_frames=int(out.ring_dropped_frames),
                adc_missed_frames=int(out.adc_missed_frames),
                overflows=int(out.overflows),
                callbacks=int(out.callbacks),
                cb_max_ns=max(last.cb_max_ns, int(out.cb_max_ns)),
                cb_gap_max_ns=max(last.cb_gap_max_ns, int(out.cb_gap_max_ns)),
                ring_high_water=max(last.ring_high_water, int(out.ring_high_water)),
                period_frames=int(out.period_frames),
            )
            return self._totals

    def _reset(self) -> None:
        """Empty the ring: only while stopped, when no callback runs."""
        with self._lock:
            if self._ptr is not None:
                self._rt.lib.rt_stream_reset(self._ptr)

    def _free(self) -> None:
        with self._lock:
            ptr, self._ptr = self._ptr, None
            if ptr is not None:
                self._rt.lib.rt_stream_free(ptr)


class RtInput(_RtStream):
    """A PortAudio input stream whose callback is haywire-audiocore's; a reader thread hands on its blocks.

    Implements ``InputStream``. The reader calls ``callback`` with each ``block_frames`` block, the
    device's overflows and the frames lost since its last call (the ADC gaps the C callback counted,
    and the frames the full ring dropped) given with the first block of each batch.

    Args:
        rt: The library (``rt_library``).
        sd: The ``sounddevice`` module.
        device: PortAudio's device index or name.
        sample_rate: Frames per second.
        channels: Interleaved channels.
        block_frames: Frames of each block handed to ``callback``, and of each device period asked.
        callback: The ``InputCallback``.
        extra_settings: Host API settings (``sounddevice.WasapiSettings``), or ``None``.

    Raises:
        sounddevice.PortAudioError: The stream does not open.
        MemoryError: The ring cannot be made.
    """

    #: PortAudio reports a device that stops by its silence.
    failure: str | None = None

    def __init__(
        self,
        rt: RtLibrary,
        sd: Any,
        device: str | int | None,
        sample_rate: int,
        channels: int,
        block_frames: int,
        callback: InputCallback,
        extra_settings: Any = None,
    ) -> None:
        ring_frames = round(RING_SECONDS * sample_rate)
        stream = rt.lib.rt_input_new(channels, float(sample_rate), ring_frames, block_frames)
        if stream == rt.ffi.NULL:
            raise MemoryError(f"no input ring of {ring_frames} frames × {channels} channels")
        super().__init__(rt, stream)
        self._callback = callback
        self.sample_rate = sample_rate
        self._channels = channels
        self._block = block_frames
        self._read_s = read_seconds(sample_rate, block_frames)
        self._seen = RtCounts()
        """The counters as the reader last handed them on."""
        self._buffer = np.zeros((READ_BLOCKS * block_frames, channels), dtype=np.float32)
        self._buffer_ptr = rt.ffi.cast("float *", rt.ffi.from_buffer(self._buffer))
        self._stream = self._open_portaudio(
            sd,
            "input",
            "rt_pa_input_callback",
            device,
            sample_rate,
            channels,
            block_frames,
            "low",
            extra_settings,
        )
        self._stop = threading.Event()
        self._reader: threading.Thread | None = None

    @property
    def latency(self) -> float:
        return float(self._stream.latency)

    def start(self) -> None:
        # Stopped, no callback and no reader runs: what the ring holds is from before, no loss.
        self._reset()
        self._stream.start()
        self._stop.clear()
        self._reader = threading.Thread(target=self._read, name="audio-in-reader", daemon=True)
        self._reader.start()

    def stop(self) -> None:
        self._stream.stop()
        self._stop_reader()

    def close(self) -> None:
        try:
            self._stream.close()
        finally:
            self._stop_reader()
            self._free()

    def _stop_reader(self) -> None:
        self._stop.set()
        reader, self._reader = self._reader, None
        if reader is not None and reader is not threading.current_thread():
            reader.join(timeout=2.0)

    def _read(self) -> None:
        # The reader thread: drain the ring, then sleep half a block.
        while not self._stop.wait(self._read_s):
            try:
                self.drain()
            except Exception:
                # Boundary: the reader thread. A failing callback must not end the recording.
                logger.exception("the audio input reader failed; it reads on")

    def drain(self) -> int:
        """Hand every whole block the ring holds to the callback; return the frames handed on.

        The losses since the last block handed on go with the first block; with no block to carry
        them, they wait for the next one.
        """
        counts = self._poll()
        seen = self._seen
        overflowed = counts.overflows > seen.overflows
        missed = (counts.adc_missed_frames - seen.adc_missed_frames) + (
            counts.ring_dropped_frames - seen.ring_dropped_frames
        )
        handed = 0
        capacity = self._buffer.shape[0]
        while True:
            with self._lock:
                if self._ptr is None:
                    break
                frames = int(self._rt.lib.rt_input_read(self._ptr, self._buffer_ptr, capacity))
            for start in range(0, frames, self._block):
                self._callback(self._buffer[start : start + self._block], overflowed, missed)
                overflowed, missed = False, 0
            handed += frames
            if frames < capacity:
                break
        if handed:
            self._seen = counts
        return handed


def output_ring_frames(latency: float | None, sample_rate: int) -> int:
    """Return the frames an output's ring holds: the Device Buffer, and at least two device periods.

    ``None`` (the device's default buffer) keeps two periods: the device's own buffer is the rest.

    Example:
        >>> [output_ring_frames(latency, 48000) for latency in (0.02, 0.005, None)]
        [960, 512, 512]
    """
    least = OUTPUT_MIN_PERIODS * OUTPUT_BLOCK
    return least if latency is None else max(round(latency * sample_rate), least)


class RtOutput(_RtStream):
    """A PortAudio output stream whose callback is haywire-audiocore's, playing what ``write`` queues.

    Implements ``OutputStream``. The ring holds the Device Buffer (``output_ring_frames``); at each
    device period the C callback takes a period from it and plays zeros for whatever it lacks, so
    the room ``write_available`` reports grows by a period at a time, as a device's does, and the
    ring keeps playing while the rest of the program holds the interpreter. PortAudio is asked for
    its lowest latency: the ring, not PortAudio's buffer, is the Device Buffer. With ``latency``
    ``None`` it is asked for its default (``"high"``) and the ring holds two periods.

    Args:
        rt: The library (``rt_library``).
        sd: The ``sounddevice`` module.
        device: PortAudio's device index or name.
        sample_rate: Frames per second.
        channels: Interleaved channels.
        latency: The Device Buffer in seconds; ``None`` for the device's default.
        extra_settings: Host API settings (``sounddevice.WasapiSettings``), or ``None``.

    Raises:
        sounddevice.PortAudioError: The stream does not open.
        MemoryError: The ring cannot be made.
    """

    #: PortAudio reports a device that stops by its silence (the Line's watch of the room).
    failure: str | None = None

    def __init__(
        self,
        rt: RtLibrary,
        sd: Any,
        device: str | int | None,
        sample_rate: int,
        channels: int,
        latency: float | None,
        extra_settings: Any = None,
    ) -> None:
        self._fill = output_ring_frames(latency, sample_rate)
        stream = rt.lib.rt_output_new(channels, self._fill)
        if stream == rt.ffi.NULL:
            raise MemoryError(f"no output ring of {self._fill} frames × {channels} channels")
        super().__init__(rt, stream)
        self._sample_rate = sample_rate
        self._channels = channels
        self._stream = self._open_portaudio(
            sd,
            "output",
            "rt_pa_output_callback",
            device,
            sample_rate,
            channels,
            OUTPUT_BLOCK,
            "high" if latency is None else "low",
            extra_settings,
        )

    @property
    def buffer_frames(self) -> int:
        """The ring's size: what ``write_available`` reads when the ring is empty.

        The device's own buffer (PortAudio's latency) is not counted: the feeder reads
        ``buffer_frames - write_available`` as what the device still holds, and the device's
        buffer holds nothing once the ring is empty.
        """
        return self._fill

    @property
    def write_available(self) -> int:
        with self._lock:
            ptr = self._ptr
            return int(self._rt.lib.rt_write_available(ptr)) if ptr is not None else 0

    def start(self) -> None:
        # Started again after a pause: what the ring still holds is from before it, and never plays.
        # Nothing reads or writes it now: the stream is stopped, and the Line feeds no more.
        self._reset()
        self._stream.start()

    def stop(self) -> None:
        self._stream.stop()

    def close(self) -> None:
        try:
            self._stream.close()
        finally:
            self._free()

    def write(self, data: np.ndarray) -> bool:
        """Queue ``data`` (frames, channels) without waiting; return whether the ring ran dry since the last.

        Frames beyond the ring's room are not queued: the Line writes no more than ``write_available``.
        """
        frames = np.ascontiguousarray(data, dtype=np.float32)
        with self._lock:
            ptr = self._ptr
            if ptr is None:
                return False
            ffi, lib = self._rt.ffi, self._rt.lib
            lib.rt_output_write(ptr, ffi.cast("float *", ffi.from_buffer(frames)), len(frames))
            return bool(lib.rt_output_ran_dry(ptr))
