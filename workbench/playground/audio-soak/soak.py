#!/usr/bin/env python3
"""The audio soak (haywire#232 part 3): run live audio graphs headless and push one axis until it fails.

# A command-line tool: it reports on stdout.
# ruff: noqa: T201

Runs a graph in this process with the Interpreter, as the studio runs it but without the UI, and
measures it with ``probe.py``: the input callback's time, gap and lag (PortAudio's, or JACK's on
Linux), the frames that reach the Input Line, the GIL's wait, Device In's and Device Out's
counters, the drift FIFO, CPU and memory, one JSON line a second; with ``--latency`` the end-to-end
latency through a loopback device (BlackHole on macOS, a PipeWire virtual source on Linux).

Graphs (``--graph``):

- ``loop``: Begin Play → Device In ← Audio Event → [``--chain`` Mix to Mono hops] → Device Out, and
  ``--subscribers`` - 1 more Audio Events on the same Device In, each with its own chain to a sink.
- ``speech``: haybale-speech's demo graph (Device In → Audio Event → Clip Segmenter → Clip Event →
  Transcribe → Print) with the ``loop`` path beside it on a second Audio Event; the loopback plays
  a speech fixture and the harness times end of speech → text.

Every knob is a flag; ``--help`` lists them. Results go to ``results/<name>.jsonl`` (one line a
second plus events) and ``results/<name>.summary.json``. ``report.py`` turns them into tables.

Run it with a soak environment (``make_env.sh``)::

    PY=.haywire/soak-env-3.12/bin/python
    $PY workbench/playground/audio-soak/soak.py --name base --minutes 2 --latency
"""

from __future__ import annotations

import argparse
import functools
import gc
import importlib
import json
import logging
import os
import platform
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))

from probe import CallbackProbe, GilWatch, Sampler  # noqa: E402

SPEECH_DEMO = Path("examples/live_speech_to_text.haywire")
SPEECH_FIXTURE = Path("tests/fixtures/quick-brown-fox.wav")


# --------------------------------------------------------------------------------------------- setup


def boot() -> Any:
    """Load every library of the environment, as the studio does, with no UI and no file watching."""
    from haywire.core.di.config import create_library_system_service, set_global_injector, set_library_system
    from haywire.core.di.context import set_workspace_root

    set_workspace_root(ROOT)
    service = create_library_system_service(
        workspace_root=str(ROOT), enable_file_watching=False, watch_settings=False
    )
    set_library_system(service)
    set_global_injector(service.injector)
    return service


def patch_knobs(args: argparse.Namespace) -> dict[str, Any]:
    """Set the knobs that are module constants or per-device settings, in this process only."""
    from haybale_audio.io import lines
    from haybale_audio.nodes import device_out

    lines.LINE_BLOCK = args.line_block
    lines.CHUNK_FRAMES = args.chunk
    if args.python_callbacks:  # the Audio setting Python callbacks, for this process (#323 F-b)
        from haybale_audio.io import portaudio_system

        portaudio_system.rt_library = lambda: None
    buffer_s = args.buffer_ms / 1000 if args.buffer_ms is not None else None
    device_out.device_buffer = lambda saved: buffer_s  # instead of ~/.haywire/audio-devices.toml
    return {
        "line_block": lines.LINE_BLOCK,
        "chunk": lines.CHUNK_FRAMES,
        "buffer_s": buffer_s,
        "python_callbacks": args.python_callbacks,
    }


def _key(module: str, cls: str) -> str:
    return getattr(importlib.import_module(module), cls).class_identity.registry_key


def _node(graph: Any, module: str, cls: str, x: int, y: int = 0) -> Any:
    wrapper = graph.create_node_wrapper(_key(module, cls), position=(x, y))
    assert wrapper is not None, f"cannot make {cls}"
    return wrapper


def _edge(graph: Any, src: Any, outlet: str, dst: Any, inlet: str) -> None:
    edge = graph.create_edge_wrapper(src.node_id, outlet, dst.node_id, inlet)
    assert edge is not None, f"cannot wire {outlet} -> {inlet}"


def new_graph(name: str) -> Any:
    from haywire.core.graph.base import BaseGraph
    from haywire.core.graph.scheduler import SyncScheduler

    return BaseGraph(filestem=name, validation_scheduler=SyncScheduler())


A = "haybale_audio.nodes"


def add_loop(graph: Any, args: argparse.Namespace, device_in: Any, y: int = 0) -> dict[str, Any]:
    """Audio Event(s) on ``device_in``; the first one's path ends in Device Out."""
    handles: dict[str, Any] = {"events": [], "chain": [], "outs": []}
    for s in range(args.subscribers):
        event = _node(graph, f"{A}.audio_event", "AudioEventNode", 200, y + 300 * s)
        _edge(graph, event, "listen_callback", device_in, "callbacks")
        handles["events"].append(event)
        source, port = event, "audio"
        for c in range(args.chain):
            hop = _node(graph, f"{A}.to_mono", "MixToMonoNode", 400 + 150 * c, y + 300 * s + 120)
            _edge(graph, source, port, hop, "audio")
            source, port = hop, "mono"
            handles["chain"].append(hop)
        if s == 0 or args.outs_per_subscriber:
            out = _node(graph, f"{A}.device_out", "DeviceOutNode", 500 + 150 * args.chain, y + 300 * s)
            out.node.output.device = args.out_device
            out.node.output.prefill = args.prefill
            _edge(graph, event, "block_ready", out, "write")
            _edge(graph, source, port, out, "audio")
            handles["outs"].append(out)
        else:
            # A sink that pulls the chain each block without a device: Mix to Mono's own output feeds
            # a Clip Segmenter (it only measures the level unless a clip is cut).
            sink = _node(
                graph, f"{A}.clip_segmenter", "ClipSegmenterNode", 500 + 150 * args.chain, y + 300 * s
            )
            sink.node.segmenting.threshold = 2.0  # never loud: no clip is cut
            _edge(graph, event, "block_ready", sink, "add")
            _edge(graph, source, port, sink, "audio")
    return handles


def build_loop(args: argparse.Namespace) -> tuple[Any, dict[str, Any]]:
    graph = new_graph("soak_loop")
    begin = _node(graph, "haybale_core.nodes.events.begin_play_event", "BeginPlayEventNode", -200)
    device_in = _node(graph, f"{A}.device_in", "DeviceInNode", 0)
    device_in.node.recording.device = args.in_device
    device_in.node.recording.channels = args.in_channels
    device_in.node.recording.block_size = args.block
    _edge(graph, begin, "exec", device_in, "start")
    handles = add_loop(graph, args, device_in)
    handles["ins"] = [device_in]
    previous = device_in
    for extra in range(1, args.devices_in):
        # More Device Ins: each its own (or the same) device, each with one subscriber and no output.
        # A sequence outlet takes one edge, so each starts from the one before it (Started → Start).
        din = _node(graph, f"{A}.device_in", "DeviceInNode", 0, 1000 + 300 * extra)
        din.node.recording.device = args.extra_in_device or args.in_device
        din.node.recording.block_size = args.block
        _edge(graph, previous, "started", din, "start")
        previous = din
        event = _node(graph, f"{A}.audio_event", "AudioEventNode", 200, 1000 + 300 * extra)
        _edge(graph, event, "listen_callback", din, "callbacks")
        handles["ins"].append(din)
    return graph, handles


def speech_repo() -> Path:
    """The haybale-speech tree the soak environment installed (``make_env.sh`` exports it)."""
    exports = sorted((ROOT / ".haywire").glob("haybale-speech-*"), key=lambda p: p.stat().st_mtime)
    if exports:
        return exports[-1]
    import haybale_speech

    return Path(haybale_speech.__file__).resolve().parents[3]


def build_speech(args: argparse.Namespace) -> tuple[Any, dict[str, Any]]:
    repo = speech_repo()
    graph = new_graph("soak_speech")
    assert graph.load_from_file(str(repo / SPEECH_DEMO)), "the speech demo graph did not load"
    graph.force_validation()
    nodes = list(graph.node_wrappers.values())
    device_in = next(n for n in nodes if type(n.node).__name__ == "DeviceInNode")
    device_in.node.recording.device = args.in_device
    device_in.node.recording.channels = args.in_channels
    device_in.node.recording.block_size = args.block
    handles = add_loop(graph, args, device_in, y=600)
    handles["ins"] = [device_in]
    handles["segmenter"] = next(n for n in nodes if type(n.node).__name__ == "ClipSegmenterNode")
    handles["transcribe"] = next(n for n in nodes if type(n.node).__name__ == "TranscribeNode")
    return graph, handles


# ------------------------------------------------------------------------------------------- loads


def make_slow(node: Any, slow_us: float, dsp_taps: int) -> None:
    """Make one Mix to Mono hop slow: ``slow_us`` of pure Python, and/or an FIR of ``dsp_taps`` taps."""
    worker = node.worker
    taps = (
        np.random.default_rng(0).standard_normal(dsp_taps).astype(np.float32) / dsp_taps
        if dsp_taps
        else None
    )

    def slow(context: Any, audio: Any = None) -> Any:
        if slow_us:
            end = time.perf_counter() + slow_us / 1e6
            x = 0
            while time.perf_counter() < end:  # pure Python: holds the GIL, gives it up every switch interval
                x += 1
        if taps is not None and audio is not None:
            for ch in audio.data:
                np.convolve(ch, taps, mode="same")
        return worker(context, audio)

    node.worker = slow


class Pressure:
    """GIL pressure from outside the audio threads, on threads of their own."""

    def __init__(self, args: argparse.Namespace, sampler: Sampler) -> None:
        self.args, self.sampler = args, sampler
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []
        self.heap: list[Any] = []

    def start(self) -> None:
        a = self.args
        if a.hog_ms:
            self._spawn(self._hog, "soak-hog")
        if a.gc_every:
            # A heap of small objects, as a studio holds: a full collection walks all of them.
            self.heap = [{"i": i, "l": [i]} for i in range(a.gc_objects)]
            self._spawn(self._gc, "soak-gc")
        if a.imports:
            self._spawn(self._imports, "soak-imports")
        if a.busy_threads:
            for i in range(a.busy_threads):
                self._spawn(self._busy, f"soak-busy-{i}")

    def stop(self) -> None:
        self._stop.set()
        for t in self._threads:
            t.join(timeout=10)

    def _spawn(self, target: Any, name: str) -> None:
        t = threading.Thread(target=target, name=name, daemon=True)
        t.start()
        self._threads.append(t)

    def _hog(self) -> None:
        """One C call that holds the GIL for about ``hog_ms``: sorting a list of ints never lets go."""
        n = 200_000
        data = list(np.random.default_rng(1).integers(0, 1 << 30, n))
        t0 = time.perf_counter()
        sorted(data)
        per = (time.perf_counter() - t0) / n
        size = max(1000, int(self.args.hog_ms / 1000 / per))
        data = list(np.random.default_rng(2).integers(0, 1 << 30, size))
        while not self._stop.wait(self.args.hog_every):
            t0 = time.perf_counter()
            sorted(data)
            self.sampler.mark("hog", ms=round((time.perf_counter() - t0) * 1000, 1))

    def _gc(self) -> None:
        while not self._stop.wait(self.args.gc_every):
            t0 = time.perf_counter()
            gc.collect()
            self.sampler.mark(
                "gc", ms=round((time.perf_counter() - t0) * 1000, 1), objects=len(gc.get_objects())
            )

    def _imports(self) -> None:
        for name in self.args.imports.split(","):
            if self._stop.wait(self.args.import_after):
                return
            t0 = time.perf_counter()
            try:
                importlib.import_module(name)
                ok = True
            except Exception as exc:
                ok = repr(exc)
            self.sampler.mark("import", module=name, ms=round((time.perf_counter() - t0) * 1000, 1), ok=ok)

    def _busy(self) -> None:
        x = 0
        while not self._stop.is_set():
            x += 1


# ----------------------------------------------------------------------------------------- measures


def collect(handles: dict[str, Any]) -> dict[str, Any]:
    row: dict[str, Any] = {}
    lost = overflows = missed = 0
    for din in handles["ins"]:
        device = getattr(din.node, "hb_input", None)
        if device is not None:
            lost += device.lost
            overflows += device.overflows
            missed += getattr(device, "missed_frames", 0)  # counted since #344
            row.setdefault("in_block", device.block_frames)
            row.setdefault("in_latency_ms", round(device.latency * 1000, 2))
            line = device.line
            stream = getattr(getattr(line, "_stream", None), "_stream", None)
            if stream is not None and "in_cpu_load" not in row:
                row["in_cpu_load"] = round(float(stream.cpu_load), 4)
            if device.waiting:
                row["in_waiting"] = device.waiting
    row["in_lost"], row["in_overflows"], row["in_missed"] = lost, overflows, missed
    stalls = late = dropped = overruns = 0
    for out in handles["outs"]:
        output = getattr(out.node, "hb_output", None)
        if output is None:
            continue
        stalls += output.underruns
        late += output.late_writes
        dropped += output.dropped
        overruns += output.overruns
        if "out_queue_ms" not in row:
            row["out_queue_ms"] = round(output.queue_ms, 2)
            row["out_depth"] = output.depth
            row["out_period"] = output.period_frames
            row["out_device_frames"] = output.line.device_frames if output.line else None
            # The output's path: C (haywire-audiocore's ring, #323 slice 3) or Python (blocking).
            row["out_path"] = {True: "C", False: "Python", None: None}[output.c_callback]
            buffer = output._buffer
            if buffer is not None:
                row["out_target"] = buffer.target
                row["drift_integral"] = round(buffer._drift._integral, 3)
            if output.waiting:
                row["out_waiting"] = output.waiting
    row.update(out_stalls=stalls, out_late=late, out_dropped=dropped, out_overrun_frames=overruns)
    return row


def speech_times(handles: dict[str, Any]) -> list[dict[str, Any]]:
    """Wrap Transcribe's worker: when each text came out, and how long the model took."""
    done: list[dict[str, Any]] = []
    node = handles["transcribe"].node
    worker = node.worker

    @functools.wraps(worker)  # the node reads its worker's signature to find the ports it takes
    def timed(context: Any, *a: Any, **k: Any) -> Any:
        t0 = time.monotonic()
        result = worker(context, *a, **k)
        text = node.ports["text"].get_value() if "text" in node.ports else None
        done.append({"start": t0, "end": time.monotonic(), "text": text})
        return result

    node.worker = timed
    return done


def speech_fixture(rate: int, amp: float) -> np.ndarray:
    import samplerate
    import soundfile as sf

    repo = speech_repo()
    data, sr = sf.read(str(repo / SPEECH_FIXTURE), dtype="float32", always_2d=True)
    mono = data.mean(axis=1)
    if sr != rate:
        mono = samplerate.resample(mono, rate / sr, "sinc_best").astype(np.float32)
    return (mono / max(1e-6, float(np.abs(mono).max())) * amp).astype(np.float32)


def churn(
    interpreter: Any,
    graph: Any,
    handles: dict[str, Any],
    args: argparse.Namespace,
    sampler: Sampler,
    probe: CallbackProbe,
) -> dict[str, Any]:
    """Stop and start the run ``--cycles`` times; each start must play again, each stop must return."""
    results = {
        "cycles": 0,
        "stop_s": [],
        "first_block_s": [],
        "hangs": 0,
        "silent_starts": 0,
        "dead_inputs": 0,
    }
    for i in range(args.cycles):
        if args.max_in_peak and probe.peak > args.max_in_peak:
            sampler.mark("guard_stop", peak=probe.peak)
            break
        t0 = time.monotonic()
        interpreter.stop_execution(timeout=10.0)
        stop_s = time.monotonic() - t0
        results["stop_s"].append(round(stop_s, 3))
        if stop_s > 9.5:
            results["hangs"] += 1
            sampler.mark("hang", cycle=i, stop_s=stop_s)
        time.sleep(args.off_s)
        interpreter.load_graph(graph)
        interpreter.start_execution()
        t1 = time.monotonic()
        while time.monotonic() - t1 < 5:
            device = getattr(handles["ins"][0].node, "hb_input", None)
            out = getattr(handles["outs"][0].node, "hb_output", None) if handles["outs"] else None
            if device is not None and device.running and (out is None or out.depth > 0):
                break
            time.sleep(0.01)
        else:
            results["silent_starts"] += 1
            sampler.mark("silent_start", cycle=i)
        results["first_block_s"].append(round(time.monotonic() - t1, 3))
        results["cycles"] += 1
        # The input must still deliver at the end of the on-period: a Line that opens and then stops
        # (#343) passes the check above.
        time.sleep(max(0.0, args.on_s - 0.5))
        calls = probe.calls
        time.sleep(0.5)
        delivered = probe.calls - calls
        if delivered == 0:
            results["dead_inputs"] += 1
        sampler.mark(
            "cycle",
            n=i,
            stop_s=round(stop_s, 3),
            first_s=results["first_block_s"][-1],
            callbacks_last_05s=delivered,
        )
    return results


class Editor:
    """Edits the running graph: adds a Print node and an edge, removes them, again and again."""

    def __init__(self, graph: Any, handles: dict[str, Any], every: float, sampler: Sampler) -> None:
        self.graph, self.handles, self.every, self.sampler = graph, handles, every, sampler
        self._stop = threading.Event()
        self.edits = 0
        self.errors: list[str] = []
        self._thread = threading.Thread(target=self._run, name="soak-editor", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=10)

    def _run(self) -> None:
        while not self._stop.wait(self.every):
            try:
                t0 = time.perf_counter()
                hop = _node(self.graph, f"{A}.to_mono", "MixToMonoNode", 900, -300)
                _edge(self.graph, self.handles["events"][0], "audio", hop, "audio")
                self.graph.remove_node_wrapper(hop)
                self.edits += 1
                self.sampler.mark("edit", ms=round((time.perf_counter() - t0) * 1000, 1))
            except Exception as exc:
                self.errors.append(repr(exc))
                self.sampler.mark("edit_error", error=repr(exc))


# --------------------------------------------------------------------------------------------- main


def _command(*cmd: str) -> str:
    try:
        return subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception:
        return "?"


def environment() -> dict[str, Any]:
    try:
        import sounddevice as sd

        portaudio = sd.get_portaudio_version()[1]
    except Exception as exc:  # Linux without libportaudio: the JACK path needs none
        portaudio = f"none ({exc!r})"
    env = {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "machine": platform.machine(),
        "portaudio": portaudio,
        "commit": _command("git", "rev-parse", "--short", "HEAD"),
        "switch_interval_s": sys.getswitchinterval(),
    }
    if sys.platform.startswith("linux"):
        env["pipewire"] = _command("pipewire", "--version").splitlines()[-1:]
    return env


class LoopbackProcess:
    """``probe.py``'s loopback, in a process of its own (see ``loopback_main``); read like a probe."""

    def __init__(self, args: argparse.Namespace, out_dir: Path) -> None:
        self.path = out_dir / f"{args.name}.loopback.jsonl"
        mode = "speech" if args.graph == "speech" else "clicks"
        cmd = [
            sys.executable,
            str(HERE / "probe.py"),
            "--device",
            args.loop_device,
            "--ref",
            str(args.ref_ch),
            "--backend",
            args.loop_backend,
        ]
        cmd += ["--cap", str(args.cap_ch), "--mode", mode, "--out", str(self.path)]
        if mode == "speech":
            import soundfile as sf

            wav = out_dir / "speech-48k.wav"
            sf.write(str(wav), speech_fixture(48000, args.speech_amp), 48000)
            cmd += ["--speech", str(wav), "--every", str(args.speech_every)]
        self.cmd = cmd
        self.proc: subprocess.Popen[bytes] | None = None
        self._read = 0

    def start(self) -> None:
        self.proc = subprocess.Popen(self.cmd)
        time.sleep(1.5)  # the stream is open and clicking before the graph starts

    def stop(self) -> None:
        if self.proc is not None:
            self.proc.terminate()
            self.proc.wait(timeout=10)

    def _rows(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        return [json.loads(line) for line in self.path.read_text().splitlines() if line.strip()]

    def take(self) -> dict[str, Any]:
        rows = self._rows()
        new, self._read = rows[self._read :], len(rows)
        lat = [r["latency_ms"] for r in new if r.get("latency_ms") is not None]
        return {"latency_ms": round(float(np.median(lat)), 2) if lat else None}

    def totals(self) -> dict[str, Any]:
        last = self._rows()[-1:] or [{}]
        return last[0].get("totals", {"error": "the loopback wrote no totals"})

    def speech_ends(self) -> list[float]:
        last = self._rows()[-1:] or [{}]
        return list(last[0].get("speech_ends", []))


def parse(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--name", required=True, help="results/<name>.jsonl and .summary.json")
    p.add_argument("--graph", choices=("loop", "speech"), default="loop")
    p.add_argument("--minutes", type=float, default=1.0)
    p.add_argument(
        "--warmup",
        type=float,
        default=8.0,
        help="seconds before the summary counts; past the input's dropout at start on one device (#343)",
    )
    g = p.add_argument_group("devices")
    g.add_argument("--in-device", default="BlackHole 16ch")
    g.add_argument("--in-channels", default="16-16", help="Device In's Channels setting")
    g.add_argument("--out-device", default="BlackHole 16ch")
    g.add_argument(
        "--devices-in", type=int, default=1, help="Device In nodes (the extra ones have no output)"
    )
    g.add_argument("--extra-in-device", default=None, help="device of the extra Device Ins")
    g = p.add_argument_group("block size and ring")
    g.add_argument("--block", type=int, default=256, help="Device In's Block Size")
    g.add_argument(
        "--line-block", type=int, default=256, help="frames per PortAudio input callback (LINE_BLOCK)"
    )
    g.add_argument("--chunk", type=int, default=256, help="frames per output write (CHUNK_FRAMES)")
    g.add_argument("--prefill", type=int, default=8, help="Device Out's Prefill, in blocks")
    g.add_argument(
        "--python-callbacks",
        action="store_true",
        help="record through Python callbacks where haywire-audiocore's C ones would run (#323)",
    )
    g.add_argument(
        "--buffer-ms", type=float, default=300.0, help="Device Out's Device Buffer (300: not added)"
    )
    g = p.add_argument_group("load in the graph")
    g.add_argument("--chain", type=int, default=0, help="Mix to Mono hops per subscriber")
    g.add_argument("--subscribers", type=int, default=1, help="Audio Events on Device In")
    g.add_argument("--outs-per-subscriber", action="store_true", help="every subscriber gets a Device Out")
    g.add_argument(
        "--slow-us", type=float, default=0.0, help="pure-Python busy time in the first hop, per block"
    )
    g.add_argument(
        "--dsp-taps", type=int, default=0, help="FIR taps (numpy convolve) in the first hop, per channel"
    )
    g = p.add_argument_group("GIL pressure from outside the audio threads")
    g.add_argument("--hog-ms", type=float, default=0.0, help="hold the GIL this long in one C call")
    g.add_argument("--hog-every", type=float, default=2.0)
    g.add_argument("--gc-every", type=float, default=0.0, help="full gc.collect() every N s")
    g.add_argument("--gc-objects", type=int, default=2_000_000)
    g.add_argument("--imports", default="", help="modules to import during the run, comma-separated")
    g.add_argument("--import-after", type=float, default=5.0)
    g.add_argument("--busy-threads", type=int, default=0, help="pure-Python busy threads")
    g = p.add_argument_group("churn")
    g.add_argument("--cycles", type=int, default=0, help="stop and start the run this often")
    g.add_argument("--on-s", type=float, default=1.0)
    g.add_argument("--off-s", type=float, default=0.2)
    g.add_argument("--edit-every", type=float, default=0.0, help="edit the running graph every N s")
    g = p.add_argument_group("measuring")
    g.add_argument(
        "--latency", action="store_true", help="loopback clicks: ref on --ref-ch, back on --cap-ch"
    )
    g.add_argument("--loop-device", default="BlackHole 16ch")
    g.add_argument(
        "--loop-backend",
        choices=("auto", "portaudio", "jack"),
        default="auto",
        help="the loopback's sound system; auto: JACK on Linux (probe.JackLoopback), PortAudio elsewhere",
    )
    g.add_argument("--ref-ch", type=int, default=15, help="0-based; Device In records it (--in-channels)")
    g.add_argument("--cap-ch", type=int, default=0, help="0-based; Device Out plays on it")
    g.add_argument("--speech-every", type=float, default=6.0)
    g.add_argument("--speech-amp", type=float, default=0.3)
    g.add_argument("--no-probe", action="store_true")
    g.add_argument("--save", help="write the built graph to this .haywire file and exit (for the studio)")
    g.add_argument(
        "--max-in-peak",
        type=float,
        default=0.0,
        help="stop when the input carries more than this (for an output on speakers: input must be silent)",
    )
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse(argv)
    logging.basicConfig(level=logging.WARNING)
    out_dir = HERE / "results"
    jsonl = out_dir / f"{args.name}.jsonl"
    if jsonl.exists():
        jsonl.unlink()

    probe = CallbackProbe()
    probe.watch_peak = bool(args.max_in_peak)
    if not args.no_probe or args.max_in_peak:
        probe.install()
    t0 = time.monotonic()
    boot()
    boot_s = time.monotonic() - t0
    if not args.no_probe or args.max_in_peak:
        probe.install_haybale()  # JACK's callback and the Line's frames: their modules are loaded now
    knobs = patch_knobs(args)
    graph, handles = build_speech(args) if args.graph == "speech" else build_loop(args)
    first = handles["chain"][0] if handles["chain"] else None
    if (args.slow_us or args.dsp_taps) and first is None:
        raise SystemExit("--slow-us and --dsp-taps need --chain 1 or more")
    if first is not None and (args.slow_us or args.dsp_taps):
        make_slow(first.node, args.slow_us, args.dsp_taps)
    if args.save:
        assert graph.save_to_file(args.save), f"cannot save {args.save}"
        print(f"saved {args.save}")
        return 0
    texts = speech_times(handles) if args.graph == "speech" else []

    gil = GilWatch()
    loop: LoopbackProcess | None = None
    if args.latency or args.graph == "speech":
        loop = LoopbackProcess(args, out_dir)
    probes: list[Any] = [gil] + ([] if args.no_probe else [probe]) + ([loop] if loop else [])
    sampler = Sampler(jsonl, lambda: collect(handles), probes)
    from haywire.core.execution.interpreter import Interpreter

    interpreter = Interpreter()
    interpreter.load_graph(graph)
    gc.collect()
    gil.start()
    sampler.start()
    sampler.mark("start", args=vars(args), knobs=knobs, env=environment(), boot_s=round(boot_s, 1))
    if loop is not None:
        loop.start()
    interpreter.start_execution()
    pressure = Pressure(args, sampler)
    editor = Editor(graph, handles, args.edit_every, sampler) if args.edit_every else None
    churned: dict[str, Any] | None = None
    started = time.monotonic()
    base: dict[str, Any] = {}
    try:
        time.sleep(args.warmup)
        base = collect(handles)
        sampler.mark("warm", **base)
        pressure.start()
        if editor:
            editor.start()
        if args.cycles:
            churned = churn(interpreter, graph, handles, args, sampler, probe)
        else:
            end = started + args.minutes * 60
            while time.monotonic() < end:
                time.sleep(0.5)
                if args.max_in_peak and probe.peak > args.max_in_peak:
                    sampler.mark("guard_stop", peak=probe.peak)
                    print(f"input peak {probe.peak} above --max-in-peak: stopped", flush=True)
                    break
    except KeyboardInterrupt:
        sampler.mark("interrupted")
    finally:
        pressure.stop()
        if editor:
            editor.stop()
        final = collect(handles)
        t_stop = time.monotonic()
        interpreter.stop_execution(timeout=15.0)
        stop_s = time.monotonic() - t_stop
        if loop is not None:
            loop.stop()
        gil.stop()
        sampler.stop()
        interpreter.shutdown()
        close_lines(handles)

    summary: dict[str, Any] = {
        "name": args.name,
        "args": vars(args),
        "knobs": knobs,
        "env": environment(),
        "seconds": round(time.monotonic() - started, 1),
        "stop_s": round(stop_s, 3),
        "final": final,
        "after_warmup": {
            k: final.get(k, 0) - base.get(k, 0)
            for k in ("in_lost", "in_overflows", "in_missed", "out_stalls", "out_late", "out_dropped")
        },
        "callback": probe.totals(),
        "gil_wait_max_ms": round(gil.max_late * 1000, 2),
        "in_peak": probe.peak if args.max_in_peak else None,
    }
    if loop is not None:
        summary["loopback"] = loop.totals()
    if churned is not None:
        summary["churn"] = churned
    if editor is not None:
        summary["edits"] = {"done": editor.edits, "errors": editor.errors[:5]}
    if texts and loop is not None:
        summary["speech"] = pair_speech(loop.speech_ends(), texts)
    (out_dir / f"{args.name}.summary.json").write_text(json.dumps(summary, indent=2, default=str))
    print(json.dumps({k: summary[k] for k in summary if k not in ("args",)}, indent=1, default=str)[:4000])
    return 0


def close_lines(handles: dict[str, Any]) -> None:
    """Close the device Lines now: a stopped graph only pauses them, for the grace period.

    A JACK client left open when the process ends runs its threads into Python's teardown, and the
    process ends in a segmentation fault (found on Linux, JACK on PipeWire).
    """
    from haybale_audio.manager.node_devices import device_lines

    seen: list[Any] = [device_lines()]
    for wrapper in [*handles["ins"], *handles["outs"]]:
        node = wrapper.node
        for user in (getattr(node, "hb_input", None), getattr(node, "hb_output", None)):
            seen.append(getattr(user, "_lines", None))
    closed: list[Any] = []
    for lines in seen:
        if lines is not None and not any(lines is c for c in closed):
            closed.append(lines)
            try:
                lines.close_all()
            except Exception as exc:  # teardown: say so, the results are written already
                print(f"closing the Lines failed: {exc!r}", flush=True)


def pair_speech(ends: list[float], texts: list[dict[str, Any]]) -> dict[str, Any]:
    """End of each utterance → the first text that came out after it."""
    delays, model = [], []
    for end in ends:
        after = [t for t in texts if t["end"] > end]
        if after:
            delays.append(after[0]["end"] - end)
            model.append(after[0]["end"] - after[0]["start"])
    return {
        "utterances": len(ends),
        "texts": len(texts),
        "end_to_text_s": [round(d, 3) for d in delays],
        "transcribe_s": [round(m, 3) for m in model],
        "median_end_to_text_s": round(float(np.median(delays)), 3) if delays else None,
        "max_end_to_text_s": round(float(max(delays)), 3) if delays else None,
        "sample_texts": [t["text"] for t in texts[:3]],
    }


if __name__ == "__main__":
    code = main()
    # Out without the interpreter's teardown: the sound system's threads (JACK's above all) may still
    # call into Python while it tears down, which ends the process in a segmentation fault once every
    # result is written.
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)
