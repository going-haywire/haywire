"""Callbacks in C (``haywire-audiocore``): no Python, and so no GIL, on the device's thread.

Output (``RtOutput``): each Device Out writes into a ring of its own (``RtRing``), and the
device's callback is the library's ``rt_pa_output_callback`` given a mixer, which adds up the
rings it plays. The ring is the only buffer between Device Out and the device: while the rest of
the program holds the interpreter, the device plays what the rings hold.

Input (``RtInput``): the device's callback is the library's ``rt_pa_input_callback``: it only
copies each period into a lock-free ring and counts. A reader thread of the stream drains the ring
every ``READ_SECONDS`` and hands each block of ``LINE_BLOCK`` frames to the ``InputCallback``, as
the device's thread did before. While the rest of the program holds the interpreter, the device
keeps recording into the ring; a hold longer than the ring (``RING_SECONDS``) loses the frames that
found it full, which the ring counts and the callback is told as ``missed``.

``rt_library`` loads the library once: where the package is missing, its library does not load or
its ABI is one this module does not know, it returns ``None`` and PortAudio runs its blocking
streams instead (``portaudio_system``); which path a process runs is logged once, at INFO.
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

from haybale_audio.io.rings import RingCounts
from haybale_audio.io.streams import InputCallback, OutputRing

logger = logging.getLogger(__name__)

#: The ABI versions of haywire-audiocore's library this module knows (``rt_abi_version``).
KNOWN_ABI_VERSIONS = (2,)
#: Seconds of input the ring holds while the program holds the interpreter (plan K-a): every hold
#: the soak measured but a torch import.
RING_SECONDS = 2.0
#: Blocks the reader moves out of the ring at a time; it loops until the ring is empty.
READ_BLOCKS = 32
#: Frames of each period an output asks the device for: the input's ``LINE_BLOCK``, so both
#: directions of one device ask Core Audio for the same buffer size.
OUTPUT_BLOCK = 256
#: Rings one output stream plays at most: Device Outs and test tones on one device at once.
MAX_RINGS = 32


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
                "Audio runs PortAudio's blocking streams: haywire-audiocore's ABI %s is not one of %s",
                abi,
                KNOWN_ABI_VERSIONS,
            )
            return None
        loaded = RtLibrary(ffi, lib, version("haywire-audiocore"))
    except (ImportError, OSError) as exc:
        logger.info("Audio runs PortAudio's blocking streams: haywire-audiocore did not load (%s)", exc)
        return None
    logger.info("Audio runs C callbacks (haywire-audiocore %s)", loaded.version)
    return loaded


@dataclass(frozen=True)
class RtCounts:
    """What an input stream's C callback counted since the stream opened (``rt_counters``)."""

    frames_delivered: int = 0
    ring_dropped_frames: int = 0
    adc_missed_frames: int = 0
    overflows: int = 0
    callbacks: int = 0
    cb_max_ns: int = 0
    cb_gap_max_ns: int = 0
    ring_high_water: int = 0
    period_frames: int = 0


class RtInput:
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
        self._rt = rt
        self._callback = callback
        self.sample_rate = sample_rate
        self._channels = channels
        self._block = block_frames
        self._read_s = read_seconds(sample_rate, block_frames)
        ring_frames = round(RING_SECONDS * sample_rate)
        stream = rt.lib.rt_input_new(channels, float(sample_rate), ring_frames, block_frames)
        if stream == rt.ffi.NULL:
            raise MemoryError(f"no input ring of {ring_frames} frames × {channels} channels")
        self._ptr = stream
        self._lock = threading.Lock()
        """Held for every call into the stream: the library takes one Python thread at a time."""
        self._counters = rt.ffi.new("rt_counters *")
        self._totals = RtCounts()
        """The counters as last read, with the maxima since the last ``counts``."""
        self._seen = RtCounts()
        """The counters as the reader last handed them on."""
        self._buffer = np.zeros((READ_BLOCKS * block_frames, channels), dtype=np.float32)
        self._buffer_ptr = rt.ffi.cast("float *", rt.ffi.from_buffer(self._buffer))
        try:
            # sounddevice's base stream takes a C callback and its user data as they are: PortAudio
            # calls the library's callback with the ring, and no Python runs on its thread.
            callback_ptr = rt.ffi.addressof(rt.lib, "rt_pa_input_callback")
            self._stream = sd._StreamBase(
                kind="input",
                samplerate=sample_rate,
                blocksize=block_frames,
                device=device,
                channels=channels,
                dtype="float32",
                latency="low",
                extra_settings=extra_settings,
                callback=callback_ptr,
                userdata=sd._ffi.cast("void *", int(rt.ffi.cast("uintptr_t", stream))),
            )
        except BaseException:
            rt.lib.rt_stream_free(stream)
            self._ptr = None
            raise
        self._stop = threading.Event()
        self._reader: threading.Thread | None = None

    @property
    def latency(self) -> float:
        return float(self._stream.latency)

    @property
    def delivered(self) -> int:
        """Frames the device delivered since the stream opened, counted by the C callback."""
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

    def start(self) -> None:
        # Stopped, no callback and no reader runs: what the ring holds is from before, no loss.
        with self._lock:
            self._rt.lib.rt_stream_reset(self._ptr)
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
            with self._lock:
                ptr, self._ptr = self._ptr, None
                if ptr is not None:
                    self._rt.lib.rt_stream_free(ptr)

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


class RtRing:
    """One Device Out's ring on an ``RtOutput``: ``write`` queues, the mixer's C callback plays.

    Implements ``OutputRing``. Every call goes through the output's lock: the library takes one
    Python thread at a time per mixer and its rings. Once the output closed, ``write`` queues
    nothing and ``counts`` returns the last counts.
    """

    def __init__(self, output: RtOutput, ptr: Any, capacity: int) -> None:
        self._output = output
        self._ptr = ptr
        self.capacity = capacity
        self._counters = output.rt.ffi.new("rt_counters *")
        self._last = RingCounts()

    def write(self, data: np.ndarray) -> int:
        frames = np.ascontiguousarray(data, dtype=np.float32)
        rt = self._output.rt
        with self._output.lock:
            ptr = self._ptr
            if ptr is None:
                return 0
            return int(
                rt.lib.rt_output_write(ptr, rt.ffi.cast("float *", rt.ffi.from_buffer(frames)), len(frames))
            )

    def counts(self) -> RingCounts:
        lib = self._output.rt.lib
        with self._output.lock:
            ptr = self._ptr
            if ptr is None:
                return self._last
            lib.rt_stream_counters(ptr, self._counters)
            self._last = RingCounts(
                fill=int(lib.rt_read_available(ptr)),
                dropped_frames=int(self._counters.ring_dropped_frames),
                ran_dry=bool(lib.rt_output_ran_dry(ptr)),
            )
            return self._last


class RtOutput:
    """A PortAudio output stream whose callback is haywire-audiocore's mixer: it plays the sum of its rings.

    Implements ``OutputStream``. PortAudio is asked for its lowest latency and periods of
    ``OUTPUT_BLOCK``: the rings, not PortAudio's buffer, hold the audio the device plays while
    the program holds the interpreter. ``close`` frees the mixer and every ring it made.

    Args:
        rt: The library (``rt_library``).
        sd: The ``sounddevice`` module.
        device: PortAudio's device index or name.
        sample_rate: Frames per second.
        channels: Interleaved channels.
        extra_settings: Host API settings (``sounddevice.WasapiSettings``), or ``None``.

    Raises:
        sounddevice.PortAudioError: The stream does not open.
        MemoryError: The mixer cannot be made.
    """

    #: PortAudio reports a device that stops by its silence (the Line watches ``delivered``).
    failure: str | None = None
    #: The rings hold the Minimum latency.
    holds_buffer = False

    def __init__(
        self,
        rt: RtLibrary,
        sd: Any,
        device: str | int | None,
        sample_rate: int,
        channels: int,
        extra_settings: Any = None,
    ) -> None:
        self.rt = rt
        self.lock = threading.Lock()
        """Held for every call into the mixer and its rings."""
        self._channels = channels
        mixer = rt.lib.rt_mixer_new(channels, MAX_RINGS)
        if mixer == rt.ffi.NULL:
            raise MemoryError(f"no output mixer of {channels} channels")
        self._mixer: Any = mixer
        self._rings: list[RtRing] = []
        self._counters = rt.ffi.new("rt_counters *")
        try:
            # sounddevice's base stream takes a C callback and its user data as they are: PortAudio
            # calls the library's callback with the mixer, and no Python runs on its thread.
            self._stream = sd._StreamBase(
                kind="output",
                samplerate=sample_rate,
                blocksize=OUTPUT_BLOCK,
                device=device,
                channels=channels,
                dtype="float32",
                latency="low",
                extra_settings=extra_settings,
                callback=rt.ffi.addressof(rt.lib, "rt_pa_output_callback"),
                userdata=sd._ffi.cast("void *", int(rt.ffi.cast("uintptr_t", mixer))),
            )
        except BaseException:
            rt.lib.rt_stream_free(mixer)
            self._mixer = None
            raise

    @property
    def latency(self) -> float:
        return float(self._stream.latency)

    @property
    def delivered(self) -> int:
        return self._read_counters()[0]

    @property
    def period_frames(self) -> int:
        return self._read_counters()[1]

    def _read_counters(self) -> tuple[int, int]:
        with self.lock:
            if self._mixer is None:
                return 0, 0
            self.rt.lib.rt_stream_counters(self._mixer, self._counters)
            return int(self._counters.frames_delivered), int(self._counters.period_frames)

    def ring(self, frames: int) -> RtRing:
        lib, ffi = self.rt.lib, self.rt.ffi
        with self.lock:
            ptr = lib.rt_output_new(self._channels, frames)
            if ptr == ffi.NULL:
                raise MemoryError(f"no output ring of {frames} frames × {self._channels} channels")
            ring = RtRing(self, ptr, frames)
            self._rings.append(ring)
            return ring

    def play(self, ring: OutputRing) -> None:
        assert isinstance(ring, RtRing)
        with self.lock:
            if self._mixer is None or ring._ptr is None:
                return
            if self.rt.lib.rt_mixer_add(self._mixer, ring._ptr) != 0:
                raise RuntimeError(f"the device plays {MAX_RINGS} rings already")

    def pause(self, ring: OutputRing) -> None:
        assert isinstance(ring, RtRing)
        with self.lock:
            if self._mixer is None or ring._ptr is None:
                return
            self.rt.lib.rt_mixer_remove(self._mixer, ring._ptr)  # -1: not playing, nothing to take out
            # No callback reads it any more: it may be emptied.
            self.rt.lib.rt_stream_reset(ring._ptr)

    def drop(self, ring: OutputRing) -> None:
        assert isinstance(ring, RtRing)
        with self.lock:
            ptr, ring._ptr = ring._ptr, None
            if ptr is None:
                return
            if self._mixer is not None:
                self.rt.lib.rt_mixer_remove(self._mixer, ptr)
            self.rt.lib.rt_stream_free(ptr)
            self._rings.remove(ring)

    def start(self) -> None:
        self._stream.start()

    def stop(self) -> None:
        self._stream.stop()

    def close(self) -> None:
        try:
            self._stream.close()
        finally:
            # No callback runs any more: the mixer and its rings may go.
            with self.lock:
                for ring in self._rings:
                    ptr, ring._ptr = ring._ptr, None
                    if ptr is not None:
                        self.rt.lib.rt_stream_free(ptr)
                self._rings.clear()
                mixer, self._mixer = self._mixer, None
                if mixer is not None:
                    self.rt.lib.rt_stream_free(mixer)
