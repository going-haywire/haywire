"""Measuring instruments of the audio soak: the input callback, the GIL, the process, and a loopback.

Nothing here changes haybale-audio's behaviour. ``CallbackProbe`` wraps the input callback to time
it: PortAudio's (``sounddevice.InputStream``) on macOS and Windows, JACK's (``_JackInput._process``)
on Linux; it reads the C callback's own counters where haywire-audiocore's runs (``rt_streams``,
#323), and counts the frames that reach ``InputLine._on_audio`` on any of them; ``GilWatch`` measures
how long a plain Python thread waits to run; ``Sampler`` writes one JSON line a second with every
counter; ``Loopback`` plays clicks or speech into a loopback device and finds them again where the
graph played them, and ``JackLoopback`` does the same through a JACK client of its own.
"""

# A command-line tool: it reports on stdout.
# ruff: noqa: T201

from __future__ import annotations

import json
import os
import sys
import threading
import time
import weakref
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np


def _percentiles(values: list[float]) -> dict[str, float]:
    if not values:
        return {"n": 0}
    a = np.asarray(values)
    return {
        "n": int(a.size),
        "p50": float(np.percentile(a, 50)),
        "p99": float(np.percentile(a, 99)),
        "max": float(a.max()),
    }


class LogHistogram:
    """Counts of values in log-spaced bins, 0.1 µs to 10 s: percentiles of a run in constant memory.

    A soak that kept every callback's time as a float grew about 43 MB an hour from that alone.
    """

    EDGES = np.logspace(-7, 1, 801)  # 100 bins a decade: a percentile within 2.3 %

    def __init__(self) -> None:
        self.counts = np.zeros(len(self.EDGES) - 1, dtype=np.int64)
        self.n = 0
        self.max = 0.0

    def add(self, values: list[float]) -> None:
        if values:
            self.counts += np.histogram(np.clip(values, 1e-7, 9.99), self.EDGES)[0]
            self.n += len(values)
            self.max = max(self.max, max(values))

    def percentiles(self) -> dict[str, float]:
        if not self.n:
            return {"n": 0}
        cum = np.cumsum(self.counts)

        def at(q: float) -> float:
            i = int(np.searchsorted(cum, q * self.n))
            return float(np.sqrt(self.EDGES[i] * self.EDGES[i + 1]))

        return {"n": self.n, "p50": at(0.5), "p99": at(0.99), "max": self.max}


class CallbackProbe:
    """Times every call of the input callback, from inside the sound system's realtime thread.

    Per call: ``dur`` is the Python body's time (haybale-audio's ``InputLine._on_audio`` and
    sounddevice's wrapper, or ``_JackInput._process`` with its reblocking), ``gap`` the time since
    the previous call started, and ``lag`` how long after the block was recorded the callback got to
    run, which grows when the thread waits for the GIL: PortAudio's own ``currentTime -
    inputBufferAdcTime`` at entry, or JACK's ``frames_since_cycle_start``.

    Apart from the callback, ``install_line`` counts the frames that reach ``InputLine._on_audio``,
    the same on both paths: ``line_frames`` per window, against the Line's ``sample_rate``, is the
    input that reached Python (``in_short_pct``).
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._dur: list[float] = []
        self._gap: list[float] = []
        self._lag: list[float] = []
        self._last: dict[int, float] = {}
        self.calls = 0
        self.frames: set[int] = set()
        self.all_dur = LogHistogram()
        self.all_gap = LogHistogram()
        self.total_frames = 0
        self.first_at: float | None = None
        self.last_at = 0.0
        self.watch_peak = False
        self.peak = 0.0
        """Largest input sample seen, while ``watch_peak`` (a guard against playing sound aloud)."""
        self.paths: set[str] = set()
        """The callbacks timed: ``portaudio``, ``jack``."""
        self._line_frames = 0
        self.line_frames_total = 0
        self.line_first_at: float | None = None
        self.line_last_at = 0.0
        self.line_rate = 0
        self._lines: set[int] = set()
        self._rt_streams: weakref.WeakSet[Any] = weakref.WeakSet()
        self._rt_last: dict[int, Any] = {}
        self.rt_totals: dict[str, float] = {}
        """The C callbacks' counts over the run: sums, and the maxima's maximum."""

    def install(self) -> None:
        """Wrap sounddevice's input stream: before haybale-audio opens one."""
        import sounddevice as sd

        probe = self
        original = sd.InputStream

        class ProbedInputStream(original):  # type: ignore[misc, valid-type]
            def __init__(self, *args: Any, callback: Any = None, **kwargs: Any) -> None:
                if callback is None:
                    super().__init__(*args, **kwargs)
                    return
                key = id(callback)

                def timed(indata: Any, frames: int, t: Any, status: Any) -> None:
                    start = time.perf_counter()
                    try:
                        lag = float(t.currentTime - t.inputBufferAdcTime)
                    except Exception:  # some host APIs report no times
                        lag = float("nan")
                    callback(indata, frames, t, status)
                    if probe.watch_peak:
                        probe.peak = max(probe.peak, float(np.abs(indata).max()))
                    probe._note(key, start, time.perf_counter() - start, lag, frames, "portaudio")

                super().__init__(*args, callback=timed, **kwargs)

        sd.InputStream = ProbedInputStream

    def install_haybale(self) -> None:
        """Wrap JACK's callback, find the C ones and count the Line's frames: after the libraries loaded."""
        self.install_jack()
        self.install_rt()
        self.install_line()

    def install_rt(self) -> None:
        """Keep every ``RtInput`` made, whose counters ``take`` reads: a C callback cannot be wrapped."""
        from haybale_audio.io import rt_streams

        probe = self
        original = rt_streams.RtInput.__init__

        def init(stream: Any, *args: Any, **kwargs: Any) -> None:
            original(stream, *args, **kwargs)
            probe._rt_streams.add(stream)

        rt_streams.RtInput.__init__ = init  # type: ignore[method-assign]

    def _take_rt(self) -> dict[str, Any] | None:
        """The C callbacks' counts in the window since the last look, over every open stream."""
        window = {
            "frames": 0,
            "ring_dropped": 0,
            "adc_missed": 0,
            "overflows": 0,
            "callbacks": 0,
            "cb_max_us": 0.0,
            "cb_gap_max_ms": 0.0,
            "ring_hw_ms": 0.0,
        }
        seen = False
        for stream in list(self._rt_streams):
            if stream._ptr is None:  # closed
                continue
            seen = True
            counts = stream.counts()
            last = self._rt_last.get(id(stream))
            self._rt_last[id(stream)] = counts
            per_ms = stream.sample_rate / 1000
            for key, field_name in (
                ("frames", "frames_delivered"),
                ("ring_dropped", "ring_dropped_frames"),
                ("adc_missed", "adc_missed_frames"),
                ("overflows", "overflows"),
                ("callbacks", "callbacks"),
            ):
                window[key] += getattr(counts, field_name) - (getattr(last, field_name) if last else 0)
            window["cb_max_us"] = max(window["cb_max_us"], counts.cb_max_ns / 1000)
            window["cb_gap_max_ms"] = max(window["cb_gap_max_ms"], counts.cb_gap_max_ns / 1e6)
            window["ring_hw_ms"] = max(window["ring_hw_ms"], counts.ring_high_water / per_ms)
        if not seen:
            return None
        with self._lock:
            self.paths.add("c")
            for key, value in window.items():
                if key.endswith(("max_us", "max_ms", "hw_ms")):
                    self.rt_totals[key] = max(self.rt_totals.get(key, 0.0), value)
                else:
                    self.rt_totals[key] = self.rt_totals.get(key, 0) + value
        return window

    def install_jack(self) -> None:
        """Wrap ``_JackInput._process``, which each JACK input client registers when it is made."""
        from haybale_audio.io import jack_system

        probe = self
        original = jack_system._JackInput._process
        rates: dict[int, float] = {}

        def timed(stream: Any, frames: int) -> None:
            start = time.perf_counter()
            key = id(stream)
            try:
                client = stream._client
                rate = rates.get(key) or rates.setdefault(key, float(client.samplerate))
                lag = client.frames_since_cycle_start / rate
            except Exception:  # a fake client, or a server that reports no times
                lag = float("nan")
            try:
                original(stream, frames)
            finally:
                probe._note(key, start, time.perf_counter() - start, lag, frames, "jack")

        jack_system._JackInput._process = timed  # type: ignore[method-assign]

    def install_line(self) -> None:
        """Count the frames of every block that reaches ``InputLine._on_audio``, on any path."""
        from haybale_audio.io import lines

        probe = self
        original = lines.InputLine._on_audio

        def counted(line: Any, data: np.ndarray, overflowed: bool, missed: int) -> None:
            original(line, data, overflowed, missed)
            if probe.watch_peak:
                probe.peak = max(probe.peak, float(np.abs(data).max()))
            probe._note_line(id(line), int(data.shape[0]), int(line.sample_rate or 0))

        lines.InputLine._on_audio = counted  # type: ignore[method-assign]

    def _note_line(self, key: int, frames: int, rate: int) -> None:
        now = time.perf_counter()
        with self._lock:
            self._lines.add(key)
            self._line_frames += frames
            self.line_frames_total += frames
            if self.line_first_at is None:
                self.line_first_at = now
            self.line_last_at = now
            if rate:
                self.line_rate = rate

    def _note(self, key: int, start: float, dur: float, lag: float, frames: int, path: str) -> None:
        last = self._last.get(key)
        self._last[key] = start
        with self._lock:
            self.paths.add(path)
            self.calls += 1
            self.frames.add(frames)
            self.total_frames += frames
            if self.first_at is None:
                self.first_at = start
            self.last_at = start
            self._dur.append(dur)
            self._lag.append(lag)
            if last is not None:
                self._gap.append(start - last)

    def take(self) -> dict[str, Any]:
        """The window since the last ``take``: percentiles in microseconds (gap and lag in ms)."""
        with self._lock:
            dur, gap, lag = self._dur, self._gap, self._lag
            self._dur, self._gap, self._lag = [], [], []
            self.all_dur.add(dur)
            self.all_gap.add(gap)
            line_frames, self._line_frames = self._line_frames, 0
            lines_seen = len(self._lines)
        lag = [x for x in lag if x == x]
        rt = self._take_rt()
        return {
            **({"rt": rt} if rt is not None else {}),
            "cb_dur_us": {k: (v * 1e6 if k != "n" else v) for k, v in _percentiles(dur).items()},
            "cb_gap_ms": {k: (v * 1e3 if k != "n" else v) for k, v in _percentiles(gap).items()},
            "cb_lag_ms": {k: (v * 1e3 if k != "n" else v) for k, v in _percentiles(lag).items()},
            "line_frames": line_frames,
            "line_count": lines_seen,
            "line_rate": self.line_rate,
        }

    def totals(self) -> dict[str, Any]:
        with self._lock:
            self.all_dur.add(self._dur)
            self.all_gap.add(self._gap)
            self._dur, self._gap = [], []
            dur, gap = self.all_dur.percentiles(), self.all_gap.percentiles()
        span = self.last_at - (self.first_at or self.last_at)
        line_span = self.line_last_at - (self.line_first_at or self.line_last_at)
        return {
            "rt": dict(self.rt_totals),
            "paths": sorted(self.paths),
            "calls": self.calls,
            "frames_per_s": round(self.total_frames / span, 1) if span > 0 else None,
            "line_frames_per_s": round(self.line_frames_total / line_span, 1) if line_span > 0 else None,
            "line_rate": self.line_rate,
            "lines": len(self._lines),
            "since_first_s": round(span, 1),
            "frames_per_call": sorted(self.frames),
            "cb_dur_us": {k: (v * 1e6 if k != "n" else v) for k, v in dur.items()},
            "cb_gap_ms": {k: (v * 1e3 if k != "n" else v) for k, v in gap.items()},
        }


class GilWatch:
    """A thread that asks to sleep 1 ms, again and again: what it oversleeps is the GIL's wait."""

    def __init__(self, interval: float = 0.001) -> None:
        self._interval = interval
        self._lock = threading.Lock()
        self._late: list[float] = []
        self.max_late = 0.0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="soak-gilwatch", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        while not self._stop.is_set():
            t0 = time.perf_counter()
            time.sleep(self._interval)
            late = time.perf_counter() - t0 - self._interval
            with self._lock:
                self._late.append(late)
                self.max_late = max(self.max_late, late)

    def take(self) -> dict[str, Any]:
        with self._lock:
            late, self._late = self._late, []
        return {"gil_wait_ms": {k: (v * 1e3 if k != "n" else v) for k, v in _percentiles(late).items()}}


@dataclass
class Sampler:
    """Writes one JSON line every ``interval`` seconds to ``path``.

    Each line holds the counters ``collect`` returns, the probes' windows, and the process's CPU and
    memory.
    """

    path: Path
    collect: Callable[[], dict[str, Any]]
    probes: list[Any] = field(default_factory=list)
    interval: float = 1.0
    echo_every: int = 30

    def __post_init__(self) -> None:
        import psutil

        self._proc = psutil.Process(os.getpid())
        self._proc.cpu_percent(None)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="soak-sampler", daemon=True)
        self.started = time.monotonic()
        self.rows = 0
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._file = self.path.open("a")

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=5)
        self._file.close()

    def mark(self, event: str, **data: Any) -> None:
        """Write an event line now (a phase change, a pressure burst)."""
        row = {"t": round(time.monotonic() - self.started, 3), "event": event, **data}
        self._file.write(json.dumps(row) + "\n")
        self._file.flush()

    def _run(self) -> None:
        while not self._stop.wait(self.interval):
            try:
                row: dict[str, Any] = {"t": round(time.monotonic() - self.started, 3)}
                mem = self._proc.memory_info()
                row["rss_mb"] = round(mem.rss / 2**20, 1)
                row["cpu_pct"] = self._proc.cpu_percent(None)
                row["threads"] = self._proc.num_threads()
                for probe in self.probes:
                    row.update(probe.take())
                row.update(self.collect())
            except Exception as exc:  # a sample that fails is logged, the soak goes on
                row = {"t": round(time.monotonic() - self.started, 3), "sample_error": repr(exc)}
            self._file.write(json.dumps(row) + "\n")
            self._file.flush()
            self.rows += 1
            if self.echo_every and self.rows % self.echo_every == 0:
                print(_short(row), flush=True)


def _short(row: dict[str, Any]) -> str:
    keys = ("t", "rss_mb", "cpu_pct", "in_lost", "in_overflows", "out_stalls", "out_late", "out_queue_ms")
    parts = [f"{k}={row.get(k)}" for k in keys if k in row]
    if "cb_dur_us" in row and row["cb_dur_us"].get("n"):
        parts.append(
            f"cb_p99={row['cb_dur_us']['p99']:.0f}us max_gap={row['cb_gap_ms'].get('max', 0):.1f}ms"
        )
    if "gil_wait_ms" in row and row["gil_wait_ms"].get("n"):
        parts.append(f"gil_max={row['gil_wait_ms']['max']:.1f}ms")
    if "latency_ms" in row:
        parts.append(f"lat={row['latency_ms']}")
    return "  ".join(parts)


def burst(rate: int, ms: float = 2.0, hz: float = 2000.0, amp: float = 0.5) -> np.ndarray:
    """A short Hann-windowed tone: a click that survives resampling, found by its envelope."""
    n = max(8, int(rate * ms / 1000))
    t = np.arange(n) / rate
    return (amp * np.sin(2 * np.pi * hz * t) * np.hanning(n)).astype(np.float32)


class Loopback:
    """Plays into a loopback device (BlackHole) and listens to it, on a thread of its own.

    ``ref`` is the channel the harness plays on: Device In records it. ``cap`` is a channel the
    graph's Device Out plays on. The device mixes every program's output per channel, so the
    harness's own clicks come back on ``ref`` and the graph's copies on ``cap``, both in this one
    stream, sample-exact. The latency is the distance between the two: from the device's input
    through Device In, the graph and Device Out, to the device's output. The device's own loopback
    delay is in both and cancels out.

    The stream is a blocking one, read and written from this thread: no Python runs in PortAudio's
    realtime thread for it, so the loopback itself puts no load on the callback being measured.

    Modes: ``clicks`` (a click every ``every_s``), ``speech`` (``speech`` played every ``every_s``;
    ``speech_ends`` records when each one's last frame was written, in ``time.monotonic``), ``silent``
    (nothing played, only listened to: to check what the device carries).
    """

    BLOCK = 256

    def __init__(
        self,
        device: str,
        ref: int,
        cap: int,
        mode: str = "clicks",
        every_s: float = 1.0,
        speech: np.ndarray | None = None,
        rate: int = 48000,
        threshold: float = 0.05,
    ) -> None:
        self.device, self.ref, self.cap, self.mode = device, ref, cap, mode
        self.every_s = every_s
        self.every = int(every_s * rate)
        self.rate = rate
        self.speech = speech
        self.threshold = threshold
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="soak-loopback", daemon=True)
        self._lock = threading.Lock()
        self._latencies: list[float] = []
        self.all_latencies: list[float] = []
        self.missed = 0
        self.ref_onsets: list[int] = []
        self.cap_onsets: list[int] = []
        self.speech_ends: list[float] = []
        self.peak_ref = 0.0
        self.peak_cap = 0.0
        self.error: str | None = None
        self.overflows = 0
        self.underflows = 0
        self._last_ref = self._last_cap = -rate  # the frame each channel was last loud
        self._quiet_needed = int(0.2 * rate)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=5)

    def _listen(self, in_at: int, ref: np.ndarray, cap: np.ndarray) -> None:
        """Note the loudness of a block read at frame ``in_at``; find the clicks' onsets in it."""
        ref, cap = np.abs(ref), np.abs(cap)
        self.peak_ref = max(self.peak_ref, float(ref.max()))
        self.peak_cap = max(self.peak_cap, float(cap.max()))
        if self.mode != "clicks":
            return
        for i in np.flatnonzero(ref > self.threshold):
            frame = in_at + int(i)
            if frame - self._last_ref >= self._quiet_needed:
                self.ref_onsets.append(frame)
            self._last_ref = frame
        for i in np.flatnonzero(cap > self.threshold):
            frame = in_at + int(i)
            if frame - self._last_cap >= self._quiet_needed:
                self._found(frame)
            self._last_cap = frame

    def _run(self) -> None:
        import sounddevice as sd

        try:
            index = next(
                i
                for i, d in enumerate(sd.query_devices())
                if d["name"] == self.device and d["max_input_channels"] > 0 and d["max_output_channels"] > 0
            )
            info = sd.query_devices(index)
            channels = int(min(info["max_input_channels"], info["max_output_channels"]))
            stream = sd.Stream(
                device=(index, index),
                samplerate=self.rate,
                channels=(channels, channels),
                dtype="float32",
                blocksize=self.BLOCK,
                latency="high",
            )
        except Exception as exc:
            self.error = f"loopback did not open: {exc!r}"
            return
        click = burst(self.rate)
        try:
            self._loop(stream, channels, click)
        except Exception as exc:  # the thread ends; the summary says why
            import traceback

            self.error = "".join(traceback.format_exception(exc))[-800:]

    def _loop(self, stream: Any, channels: int, click: np.ndarray) -> None:
        out_at = 0  # frames written
        in_at = 0  # frames read
        next_event = self.rate  # the first event after a second
        speech_pos = -1
        with stream:
            while not self._stop.is_set():
                out = np.zeros((self.BLOCK, channels), dtype=np.float32)
                if self.mode == "clicks":
                    while next_event < out_at + self.BLOCK:
                        i = next_event - out_at
                        n = min(len(click), self.BLOCK - i)
                        out[i : i + n, self.ref] = click[:n]
                        next_event += self.every
                elif self.mode == "speech" and self.speech is not None:
                    if speech_pos < 0 and out_at >= next_event:
                        speech_pos = 0
                    if speech_pos >= 0:
                        chunk = self.speech[speech_pos : speech_pos + self.BLOCK]
                        out[: len(chunk), self.ref] = chunk
                        speech_pos += len(chunk)
                        if speech_pos >= len(self.speech):
                            speech_pos = -1
                            next_event = out_at + self.BLOCK + self.every
                            # The last frame plays once what the stream holds ahead has played.
                            self.speech_ends.append(time.monotonic() + float(stream.latency[1]))
                if stream.write(out):
                    self.underflows += 1
                out_at += self.BLOCK
                data, overflowed = stream.read(self.BLOCK)
                if overflowed:
                    self.overflows += 1
                self._listen(in_at, data[:, self.ref], data[:, self.cap])
                in_at += self.BLOCK

    def _found(self, onset: int) -> None:
        self.cap_onsets.append(onset)
        before = [r for r in self.ref_onsets if r <= onset and onset - r < self.every]
        if not before:
            return
        latency = (onset - before[-1]) / self.rate * 1000
        with self._lock:
            self._latencies.append(latency)
            self.all_latencies.append(latency)

    def take(self) -> dict[str, Any]:
        with self._lock:
            lat, self._latencies = self._latencies, []
        row: dict[str, Any] = {}
        if self.mode == "clicks":
            row["latency_ms"] = round(float(np.median(lat)), 2) if lat else None
            row["clicks_sent"] = len(self.ref_onsets)
            row["clicks_back"] = len(self.cap_onsets)
        if self.error:
            row["loopback_error"] = self.error
        row["loop_overflows"] = self.overflows
        return row

    def totals(self) -> dict[str, Any]:
        with self._lock:
            lat = list(self.all_latencies)
        return {
            "latency_ms": _percentiles(lat) | ({"min": float(min(lat))} if lat else {}),
            "clicks_sent": len(self.ref_onsets),
            "clicks_back": len(self.cap_onsets),
            "loop_overflows": self.overflows,
            "loop_underflows": self.underflows,
            "peak_ref": self.peak_ref,
            "peak_cap": self.peak_cap,
            "error": self.error,
        }


class JackLoopback(Loopback):
    """The loopback through a JACK client of its own (Linux: PipeWire's JACK layer, or a JACK server).

    ``device`` is a JACK client that passes what it is given through, as a PipeWire virtual source
    does (``linux_run.sh``): its input ports (the ones Device Out writes) come back on its output
    ports (the ones Device In reads), port for port. The loopback writes its clicks into the device's
    input port ``ref`` and reads the device's output ports ``ref`` and ``cap``: as on BlackHole, the
    device's own delay is in both and cancels out.

    The client's process callback is Python, in this process only: it writes the click and hands
    copies of the two ports to a thread that finds the onsets. The graph's process is not touched by
    it. Its client opens through haybale-audio's ``jack_system.connect``, so PipeWire never cancels
    its thread inside Python (``.insights/project_pipewire_jack_cancel_hang.md``), and its name starts
    with ``CLIENT_PREFIX``, so it is never listed as a device. Clicks and silence only.
    """

    CLIENT = "Haywire soak loopback"

    def _run(self) -> None:
        import queue

        from haybale_audio.io import jack_system

        if self.mode == "speech":
            self.error = "speech needs the PortAudio loopback"
            return
        client = jack_system.connect(self.CLIENT)
        if client is None:
            self.error = "loopback did not open: no JACK server answers"
            return
        try:
            self._run_client(client, queue.SimpleQueue())
        except Exception as exc:  # the thread ends; the summary says why
            import traceback

            self.error = "".join(traceback.format_exception(exc))[-800:]
        finally:
            try:
                client.deactivate()
                client.close()
            except Exception:  # a server that went away: the client dies with the process
                pass

    def _run_client(self, client: Any, blocks: Any) -> None:
        from haybale_audio.io import jack_system

        ports = client.get_ports(is_audio=True)
        reads, _ = jack_system._grouped("input", ports)  # the device's output ports: Device In's
        writes, _ = jack_system._grouped("output", ports)  # its input ports: Device Out's
        if self.device not in reads or self.device not in writes:
            self.error = (
                f"loopback did not open: JACK lists no device '{self.device}' with both directions; "
                f"inputs {sorted(reads)}, outputs {sorted(writes)}"
            )
            return
        self.rate = int(client.samplerate)
        self.every = int(self.every_s * self.rate)
        self._last_ref = self._last_cap = -self.rate
        self._quiet_needed = int(0.2 * self.rate)
        click = burst(self.rate)
        out = client.outports.register("click")
        ref_in = client.inports.register("ref")
        cap_in = client.inports.register("cap")
        state = {"at": 0, "next": self.rate}

        def process(frames: int) -> None:
            # JACK's thread: write the click, copy the two inputs, nothing that waits.
            at = state["at"]
            buf = out.get_array()
            buf[:] = 0.0
            if self.mode == "clicks":
                while state["next"] < at + frames:
                    i = state["next"] - at
                    n = min(len(click), frames - i)
                    buf[i : i + n] = click[:n]
                    state["next"] += self.every
            blocks.put((at, ref_in.get_array().copy(), cap_in.get_array().copy()))
            state["at"] = at + frames

        def xrun(delay_usecs: float) -> None:
            self.overflows += 1

        client.set_process_callback(process)
        client.set_xrun_callback(xrun)
        client.activate()
        client.connect(out, writes[self.device][self.ref])
        client.connect(reads[self.device][self.ref], ref_in)
        client.connect(reads[self.device][self.cap], cap_in)
        while not self._stop.is_set():
            try:
                at, ref, cap = blocks.get(timeout=0.2)
            except Exception:  # queue.Empty: no cycle ran in 0.2 s
                continue
            self._listen(at, ref, cap)


def loopback_main(argv: list[str] | None = None) -> int:
    """Run a ``Loopback`` in a process of its own: one JSON line a second to ``--out``, totals at the end.

    In the process that runs the graph, a second PortAudio stream on the graph's device stops one of
    the two (PaErrorCode -9986, or no callbacks at all), so the loopback runs here. Python's
    ``time.monotonic`` is the system's clock on macOS and Linux, so the speech end times it writes
    compare with the graph process's.
    """
    import argparse
    import signal

    import soundfile as sf

    p = argparse.ArgumentParser(description="loopback latency / speech player")
    p.add_argument("--device", default="BlackHole 16ch")
    p.add_argument(
        "--backend",
        choices=("auto", "portaudio", "jack"),
        default="auto",
        help="auto: JACK on Linux, PortAudio elsewhere",
    )
    p.add_argument("--ref", type=int, default=15)
    p.add_argument("--cap", type=int, default=0)
    p.add_argument("--mode", choices=("clicks", "speech", "silent"), default="clicks")
    p.add_argument("--every", type=float, default=1.0)
    p.add_argument("--speech", help="a sound file to play in speech mode (48 kHz mono)")
    p.add_argument("--seconds", type=float, default=0, help="0: until SIGTERM")
    p.add_argument("--out", required=True)
    a = p.parse_args(argv)
    speech = None
    if a.speech:
        speech, _ = sf.read(a.speech, dtype="float32")
    kind = JackLoopback if backend(a.backend) == "jack" else Loopback
    loop = kind(a.device, a.ref, a.cap, mode=a.mode, every_s=a.every, speech=speech)
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    loop.start()
    started = time.monotonic()
    with open(a.out, "w") as f:
        while not stop.wait(1.0):
            row = {"t": round(time.monotonic() - started, 3), "mono": time.monotonic(), **loop.take()}
            f.write(json.dumps(row) + "\n")
            f.flush()
            if a.seconds and time.monotonic() - started >= a.seconds:
                break
        loop.stop()
        f.write(json.dumps({"totals": loop.totals(), "speech_ends": loop.speech_ends}) + "\n")
    return 0


def backend(choice: str) -> str:
    """The loopback's sound system: ``auto`` is JACK on Linux, where haybale-audio uses JACK too."""
    if choice != "auto":
        return choice
    return "jack" if sys.platform.startswith("linux") else "portaudio"


if __name__ == "__main__":
    code = loopback_main()
    sys.stdout.flush()
    os._exit(code)  # past the interpreter's teardown, as soak.py: the totals are written already
