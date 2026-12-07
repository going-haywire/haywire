#!/usr/bin/env python3
"""Which output design rides out the interpreter's holds with the least latency? (#323, design a)

Haywire's restriction: the audio is produced by Python (the graph's flow), in the process that
also runs the studio. Whatever holds the interpreter there delays the producer. A device can only
play through such a delay from audio already queued for it, so no design can do better than
queuing a little more than the longest hold. This spike measures how close each design comes to
that bound, with one producer and the same loads:

- ``cring``: one buffer. The producer writes straight into haywire-audiocore's C ring and the
  library's C callback plays it. No Python on the device's thread, no queue in front of the ring.
- ``blocking``: PortAudio's blocking stream (v0.6.5's and the Python path's way): the producer
  writes into PortAudio's own ring, which PortAudio's callback plays.
- ``pycb``: a Python callback that plays from a Python queue (sounddevice's callback API): the
  device's thread needs the interpreter.

The producer is a thread that makes 256-frame blocks of a 440 Hz tone, paced by the clock, like the
File Player. Each design first queues ``--buffer-ms`` of audio and keeps it queued: the queued
audio is both the latency and the protection. Loads: ``--hold-ms`` holds the interpreter twice a second
(``hold_interpreter``); ``--busy N`` runs N threads of pure Python. On a
free-threaded build (``python3.14t``) neither holds the producer.

Dropouts: the device ran dry (C ring: ``rt_output_ran_dry``; blocking: the write reports an
underflow; Python callback: the queue lacked frames). ``--capture`` records the loopback device in a
second process and counts the gaps in the tone, which counts what is heard, whatever the design.

    python spike.py --design cring --buffer-ms 40 --hold-ms 30 --device "BlackHole 16ch" \\
        --capture "BlackHole 16ch" --seconds 20 --out results/x.json
"""

# ruff: noqa: T201
from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
import sysconfig
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any

import numpy as np

RATE = 48000
FREQ = 440.0
BLOCK = 256  # the File Player's default block
CHANNELS = 2
DEVICE_BLOCK = 256  # frames per device period asked, as the C output does


# ------------------------------------------------------------------------------------------ the tone


#: Blocks between two clicks on the right channel (about a second), for the loopback's latency.
CLICK_EVERY = 188


class Tone:
    """A continuous 440 Hz sine on the left channel; on the right, a click every ``CLICK_EVERY`` blocks."""

    def __init__(self, amp: float) -> None:
        self.amp = amp
        self.n = 0
        self.blocks = 0

    def block(self, frames: int = BLOCK) -> tuple[np.ndarray, bool]:
        t = (self.n + np.arange(frames)) / RATE
        self.n += frames
        out = np.zeros((frames, CHANNELS), dtype=np.float32)
        out[:, 0] = self.amp * np.sin(2 * np.pi * FREQ * t)
        self.blocks += 1
        click = self.blocks % CLICK_EVERY == 0
        if click:
            out[:8, 1] = 0.8
        return out, click


# ---------------------------------------------------------------------------------------- the sinks


class CRing:
    """haywire-audiocore's ring and C callback: the producer writes, the C callback plays."""

    def __init__(self, device: str, buffer_frames: int, ceiling_frames: int = 0, lean: bool = False) -> None:
        import cffi
        import haywire_audiocore
        import sounddevice as sd

        ffi = cffi.FFI()
        ffi.cdef(haywire_audiocore.CDEF)
        lib = ffi.dlopen(haywire_audiocore.library_path())
        self.ffi, self.lib = ffi, lib
        # Room for the queued audio, a catch-up burst and a device period.
        self.capacity = max(buffer_frames + 4 * BLOCK + DEVICE_BLOCK, ceiling_frames)
        self.lean = lean
        self.writes = 0
        self.ptr = lib.rt_output_new(CHANNELS, self.capacity)
        self.stream = sd._StreamBase(
            kind="output",
            samplerate=RATE,
            blocksize=DEVICE_BLOCK,
            device=device,
            channels=CHANNELS,
            dtype="float32",
            latency="low",
            extra_settings=None,
            callback=ffi.addressof(lib, "rt_pa_output_callback"),
            userdata=sd._ffi.cast("void *", int(ffi.cast("uintptr_t", self.ptr))),
        )
        self.lock = threading.Lock()
        self.dry = 0
        self.overflow_frames = 0

    def queued(self) -> int:
        return self.capacity - int(self.lib.rt_write_available(self.ptr))

    def write(self, data: np.ndarray) -> None:
        with self.lock:
            src = self.ffi.cast("float *", self.ffi.from_buffer(data))
            wrote = int(self.lib.rt_output_write(self.ptr, src, data.shape[0]))
            self.overflow_frames += data.shape[0] - wrote
            self.writes += 1
            # Lean: one call into C per block; whether it ran dry is asked every 20 blocks.
            if (not self.lean or self.writes % 20 == 0) and self.lib.rt_output_ran_dry(self.ptr):
                self.dry += 1

    def device_latency(self) -> float:
        return float(self.stream.latency)

    def taking(self) -> bool:
        counters = self.ffi.new("rt_counters *")
        self.lib.rt_stream_counters(self.ptr, counters)
        return int(counters.frames_delivered) > 0

    def start(self) -> None:
        self.stream.start()

    def close(self) -> None:
        self.stream.stop()
        self.stream.close()
        self.lib.rt_stream_free(self.ptr)


class Blocking:
    """PortAudio's blocking stream: its own ring, played by PortAudio's callback."""

    def __init__(self, device: str, buffer_frames: int) -> None:
        import sounddevice as sd

        self.stream = sd.OutputStream(
            samplerate=RATE,
            device=device,
            channels=CHANNELS,
            dtype="float32",
            latency=buffer_frames / RATE,
        )
        self.dry = 0
        self.overflow_frames = 0

    def queued(self) -> int:
        return round(self.stream.latency * RATE) - int(self.stream.write_available)

    def write(self, data: np.ndarray) -> None:
        if self.stream.write(data):  # underflowed
            self.dry += 1

    def device_latency(self) -> float:
        return 0.0  # the stream's latency is its ring and the device; ``queued`` counts both

    def taking(self) -> bool:
        return True  # it started before the queue was filled

    def start(self) -> None:
        self.stream.start()

    def close(self) -> None:
        self.stream.stop()
        self.stream.close()


class PyCallback:
    """A Python callback playing from a Python queue: the device's thread needs the interpreter."""

    def __init__(self, device: str, buffer_frames: int) -> None:
        import sounddevice as sd

        self.q: deque[np.ndarray] = deque()
        self.frames = 0
        self.lock = threading.Lock()
        self.dry = 0
        self.overflow_frames = 0
        self._was_dry = False
        self.calls = 0
        self.stream = sd.OutputStream(
            samplerate=RATE,
            blocksize=DEVICE_BLOCK,
            device=device,
            channels=CHANNELS,
            dtype="float32",
            latency="low",
            callback=self._cb,
        )

    def _cb(self, outdata: Any, frames: int, t: Any, status: Any) -> None:
        self.calls += 1
        got = 0
        with self.lock:
            while got < frames and self.q:
                head = self.q[0]
                take = min(frames - got, head.shape[0])
                outdata[got : got + take] = head[:take]
                got += take
                if take == head.shape[0]:
                    self.q.popleft()
                else:
                    self.q[0] = head[take:]
            self.frames -= got
        if got < frames:
            outdata[got:] = 0
            if not self._was_dry:
                self.dry += 1
            self._was_dry = True
        else:
            self._was_dry = False
        if status.output_underflow and not self._was_dry:
            self.dry += 1  # the device ran dry before the callback ran: the interpreter was held

    def queued(self) -> int:
        return self.frames

    def write(self, data: np.ndarray) -> None:
        with self.lock:
            self.q.append(data)
            self.frames += data.shape[0]

    def taking(self) -> bool:
        return self.calls > 0

    def device_latency(self) -> float:
        return float(self.stream.latency)

    def start(self) -> None:
        self.stream.start()

    def close(self) -> None:
        self.stream.stop()
        self.stream.close()


SINKS = {"cring": CRing, "blocking": Blocking, "pycb": PyCallback}


# ------------------------------------------------------------------------------------------ the load


def hold_interpreter(ms: float) -> float:
    """Hold the interpreter for ``ms``; return the hold's length in ms.

    It spins with a switch interval longer than the hold, so no other thread gets the GIL meanwhile
    (as a long C call or a big collection does). On a free-threaded build there is no GIL, and the
    spin holds nothing.
    """
    interval = sys.getswitchinterval()
    sys.setswitchinterval(10.0)
    t = time.perf_counter()
    end = t + ms / 1000
    try:
        while time.perf_counter() < end:
            pass
    finally:
        sys.setswitchinterval(interval)
    return (time.perf_counter() - t) * 1000


HOLDS: list[float] = []
"""The length of every hold made, in ms."""


def start_load(args: argparse.Namespace, stop: threading.Event) -> None:
    if args.hold_ms:

        def hold() -> None:
            while not stop.wait(0.5):
                HOLDS.append(hold_interpreter(args.hold_ms))

        threading.Thread(target=hold, daemon=True).start()
    for _ in range(args.busy):

        def busy() -> None:
            x = 0
            while not stop.is_set():
                for i in range(10_000):
                    x += i * i  # pure Python

        threading.Thread(target=busy, daemon=True).start()


# ------------------------------------------------------------------------------------- the capture


def record_main(device: str, out: str, seconds: float) -> None:
    """Record the loopback's first two channels, with the monotonic time each callback ran."""
    import sounddevice as sd

    chunks: list[np.ndarray] = []
    # (when the block's first frame reached the input, in monotonic time; frames before the block)
    times: list[tuple[float, int]] = []
    total = 0

    def cb(indata: Any, frames: int, t: Any, status: Any) -> None:
        nonlocal total
        # PortAudio stamps the block with when it was captured, on its own clock: how long ago that
        # was, taken from the monotonic clock now.
        times.append((time.monotonic() - (t.currentTime - t.inputBufferAdcTime), total))
        chunks.append(indata[:, :2].copy())
        total += frames

    with sd.InputStream(
        device=device, samplerate=RATE, channels=2, dtype="float32", latency="low", callback=cb
    ):
        time.sleep(seconds)
    data = np.concatenate(chunks) if chunks else np.zeros((0, 2), np.float32)
    np.savez(out, data=data, times=np.array(times, dtype=np.float64))


def arrivals(times: np.ndarray, index: np.ndarray) -> np.ndarray:
    """The monotonic time each recorded frame in ``index`` reached the device's input.

    A line through every block's (first frame, capture time) evens out the callbacks' jitter.
    """
    slope, intercept = np.polyfit(times[:, 1], times[:, 0], 1)
    return intercept + slope * index


def gaps(x: np.ndarray, amp: float) -> dict[str, Any]:
    """Discontinuities of a pure sine: the two-term recurrence's residual spikes at every gap."""
    active = np.flatnonzero(np.abs(x) > amp * 0.5)
    if active.size == 0:
        return {"tone": False}
    x = x[active[0] : active[-1] + 1]
    c = 2 * np.cos(2 * np.pi * FREQ / RATE)
    r = np.abs(x[2:] - c * x[1:-1] + x[:-2])
    events, last = 0, -(10**9)
    for h in np.flatnonzero(r > 0.05 * amp):
        if h - last > RATE // 100:
            events += 1
        last = h
    return {"tone": True, "captured_s": round(x.size / RATE, 1), "gaps": events}


# -------------------------------------------------------------------------------------------- a run


def run(args: argparse.Namespace) -> dict[str, Any]:
    buffer_frames = max(round(args.buffer_ms * RATE / 1000), BLOCK)
    if args.design == "cring":
        sink: Any = CRing(args.device, buffer_frames, round(args.ceiling_ms * RATE / 1000), args.lean)
    else:
        sink = SINKS[args.design](args.device, buffer_frames)
    tone = Tone(args.amp)
    rec = None
    cap = Path(args.out).with_suffix(".npz") if args.capture else None
    if args.capture:
        rec = subprocess.Popen(
            [sys.executable, __file__, "--record", args.capture, str(cap), str(args.seconds + 3)]
        )
        time.sleep(1.0)
    # Queue the buffer, then start: the queued audio is the latency and the protection. A blocking
    # stream takes no more than its ring before it starts, so it starts first and fills up.
    if isinstance(sink, Blocking):
        sink.start()
    for _ in range(math.ceil(buffer_frames / BLOCK)):
        sink.write(tone.block()[0])
    sink.dry = 0
    if not isinstance(sink, Blocking):
        sink.start()
    # The producer's clock starts once the device takes audio: Core Audio starts a little after
    # ``start`` returns, and a clock started before would run ahead of it by that much.
    waited = time.monotonic()
    while not sink.taking() and time.monotonic() - waited < 2.0:
        time.sleep(0.001)
    stop = threading.Event()
    lows: list[int] = []
    fills: list[int] = []
    late_ms: list[float] = []
    clicks: list[float] = []

    def produce() -> None:
        if args.qos:
            # macOS: ask the scheduler to treat this thread as interactive work (QOS_CLASS_USER_INTERACTIVE).
            import ctypes

            libc = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
            libc.pthread_set_qos_class_self_np(0x21, 0)
        t0 = time.monotonic()
        n = 0
        low = 10**9
        second = t0 + 1
        while not stop.is_set():
            n += args.chunk
            due = t0 + n * BLOCK / RATE
            now = time.monotonic()
            if due > now:
                time.sleep(due - now)
            else:
                late_ms.append((now - due) * 1000)
            if not args.lean or n % 20 < args.chunk:
                q = sink.queued()
                low = min(low, q)
                fills.append(q)
            parts = []
            for _ in range(args.chunk):
                data, click = tone.block()
                if click:
                    clicks.append(time.monotonic() + len(parts) * BLOCK / RATE)
                parts.append(data)
            sink.write(parts[0] if args.chunk == 1 else np.ascontiguousarray(np.concatenate(parts)))
            if time.monotonic() >= second:
                lows.append(low)
                low, second = 10**9, second + 1

    producer = threading.Thread(target=produce, daemon=True)
    producer.start()
    time.sleep(1.0)  # past the start
    dry0 = sink.dry
    start_load(args, stop)
    time.sleep(args.seconds)
    dry = sink.dry - dry0
    stop.set()
    producer.join(2)
    sink.close()
    result: dict[str, Any] = {
        "design": args.design,
        "python": sys.version.split()[0] + ("t" if sysconfig.get_config_var("Py_GIL_DISABLED") else ""),
        "gil": bool(getattr(sys, "_is_gil_enabled", lambda: True)()),
        "device": args.device,
        "buffer_ms": args.buffer_ms,
        "hold_ms": args.hold_ms,
        "busy": args.busy,
        "seconds": args.seconds,
        "dry": dry,
        "dry_per_min": round(dry / args.seconds * 60, 1),
        "overflow_frames": sink.overflow_frames,
        # What plays out: the audio queued when a block is written, plus the device's own latency.
        "latency_ms": round(float(np.mean(fills)) / RATE * 1000 + sink.device_latency() * 1000, 1),
        "device_ms": round(sink.device_latency() * 1000, 1),
        "lowest_queued_ms": round(min(lows) / RATE * 1000, 1) if lows else None,
        "producer_late_max_ms": round(max(late_ms), 1) if late_ms else 0.0,
        "hold_measured_ms": [round(min(HOLDS), 1), round(max(HOLDS), 1)] if HOLDS else None,
        "ceiling_ms": args.ceiling_ms,
        "lean": args.lean,
        "chunk": args.chunk,
        "qos": args.qos,
    }
    if rec is not None and cap is not None:
        rec.wait(timeout=60)
        f = np.load(cap)
        data, times = f["data"], f["times"]
        # Gaps: in the tone from 2.5 s on, past the start.
        cut = int(RATE * 2.5)
        result.update(gaps(data[cut:, 0], args.amp))
        # Latency: each click's arrival against the time it was written.
        onsets = np.flatnonzero(np.diff((data[:, 1] > 0.4).astype(np.int8)) == 1) + 1
        if onsets.size and times.size > 10:
            arrived = arrivals(times, onsets)
            written = np.array(clicks)
            lat = []
            for a in arrived:
                before = written[written < a]
                if before.size and a - before[-1] < 2.0:
                    lat.append((a - before[-1]) * 1000)
            if lat:
                result["loop_latency_ms"] = round(float(np.median(lat)), 1)
                result["loop_latency_max_ms"] = round(float(np.max(lat)), 1)
                result["loop_clicks"] = len(lat)
        cap.unlink(missing_ok=True)
    return result


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "--record":
        record_main(sys.argv[2], sys.argv[3], float(sys.argv[4]))
        return 0
    p = argparse.ArgumentParser()
    p.add_argument("--design", choices=sorted(SINKS), required=True)
    p.add_argument("--buffer-ms", type=float, required=True)
    p.add_argument("--hold-ms", type=float, default=0.0)
    p.add_argument("--busy", type=int, default=0)
    p.add_argument("--device", default="BlackHole 16ch")
    p.add_argument("--capture", default=None)
    p.add_argument("--amp", type=float, default=0.5)
    p.add_argument("--seconds", type=float, default=20.0)
    p.add_argument("--out", required=True)
    p.add_argument(
        "--ceiling-ms", type=float, default=0.0, help="cring: a ring this large; it keeps a backlog"
    )
    p.add_argument("--qos", action="store_true", help="macOS: the producer thread asks for interactive QoS")
    p.add_argument("--lean", action="store_true", help="cring: one call into C per block")
    p.add_argument("--chunk", type=int, default=1, help="blocks the producer writes at once")
    args = p.parse_args()
    result = run(args)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(result, indent=1))
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
