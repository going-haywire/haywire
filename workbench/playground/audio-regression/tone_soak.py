#!/usr/bin/env python3
"""The tone test of #360, headless: Begin Play -> File Player (440 Hz, loop) -> Audio Event -> Device Out.

Runs on whatever commit the worktree has checked out (the soak env installs it editable), from the
worktree's root. ``run_commit.sh`` and ``run_hold.sh`` switch the checkout, so copy this folder
outside the repository first and set HAYWIRE_WORKTREE (results: workbench/plans/
2026-12-07-audio-regression-macos.md). Reports
Device Out's stalls / late / dropped once a second, its latency and status, and, with --capture,
records the device's loopback input in a second process and counts discontinuities in the tone.
"""

# ruff: noqa: T201
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path.cwd()
sys.path.insert(0, str(ROOT / "workbench/playground/audio-soak"))

RATE = 48000
FREQ = 440.0
A = "haybale_audio.nodes"


def write_tone(path: Path, amp: float) -> None:
    import soundfile as sf

    t = np.arange(RATE) / RATE  # 1 s = 440 whole cycles: loops seamlessly
    x = (amp * np.sin(2 * np.pi * FREQ * t)).astype(np.float32)
    sf.write(str(path), np.stack([x, x], axis=1), RATE, subtype="FLOAT")


def record_main(device: str, channel: int, out: str, seconds: float) -> None:
    import sounddevice as sd

    chunks: list[np.ndarray] = []

    def cb(indata: Any, frames: int, t: Any, status: Any) -> None:
        chunks.append(indata[:, channel].copy())

    with sd.InputStream(device=device, samplerate=RATE, channels=channel + 1, dtype="float32", callback=cb):
        time.sleep(seconds)
    np.save(out, np.concatenate(chunks) if chunks else np.zeros(0, np.float32))


def gaps(x: np.ndarray, amp: float) -> dict[str, Any]:
    """Discontinuities of a pure sine: the two-term recurrence's residual spikes at every gap."""
    active = np.flatnonzero(np.abs(x) > amp * 0.5)
    if active.size == 0:
        return {"captured_s": round(x.size / RATE, 1), "tone": False}
    x = x[active[0] : active[-1] + 1]
    c = 2 * np.cos(2 * np.pi * FREQ / RATE)
    r = np.abs(x[2:] - c * x[1:-1] + x[:-2])
    hits = np.flatnonzero(r > 0.05 * amp)
    events = []
    last = -(10**9)
    for h in hits:
        if h - last > RATE // 100:  # 10 ms apart: a new event
            events.append(int(h))
        last = h
    # silent runs inside the tone: blocks of 1 ms whose RMS is < 10 % of the tone's
    n = x.size // 48
    rms = np.sqrt((x[: n * 48].reshape(n, 48) ** 2).mean(axis=1))
    silent_ms = int((rms < amp * 0.07).sum())
    return {
        "captured_s": round(x.size / RATE, 1),
        "tone": True,
        "discontinuities": len(events),
        "per_min": round(len(events) / (x.size / RATE) * 60, 1),
        "silent_ms": silent_ms,
        "first_at_s": [round(e / RATE, 2) for e in events[:10]],
    }


def boot_() -> Any:
    from haywire.core.di.config import create_library_system_service, set_global_injector, set_library_system
    from haywire.core.di.context import set_workspace_root

    set_workspace_root(ROOT)
    service = create_library_system_service(
        workspace_root=str(ROOT), enable_file_watching=False, watch_settings=False
    )
    set_library_system(service)
    set_global_injector(service.injector)
    return service


def _node_(graph: Any, module: str, cls: str, x: int, y: int = 0) -> Any:
    import importlib

    key = getattr(importlib.import_module(module), cls).class_identity.registry_key
    wrapper = graph.create_node_wrapper(key, position=(x, y))
    assert wrapper is not None, f"cannot make {cls}"
    return wrapper


def _edge_(graph: Any, src: Any, outlet: str, dst: Any, inlet: str) -> None:
    edge = graph.create_edge_wrapper(src.node_id, outlet, dst.node_id, inlet)
    assert edge is not None, f"cannot wire {outlet} -> {inlet}"


def new_graph_(name: str) -> Any:
    from haywire.core.graph.base import BaseGraph
    from haywire.core.graph.scheduler import SyncScheduler

    return BaseGraph(filestem=name, validation_scheduler=SyncScheduler())


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--name", required=True)
    p.add_argument("--device", default="MacBook Pro Speakers")
    p.add_argument("--buffer-ms", type=float, default=100.0)
    p.add_argument("--seconds", type=float, default=60.0)
    p.add_argument("--warmup", type=float, default=3.0)
    p.add_argument("--sample-every", type=float, default=1.0)
    p.add_argument("--amp", type=float, default=0.003)
    p.add_argument("--python-callbacks", action="store_true")
    p.add_argument("--capture", default=None, help="loopback input device to record (e.g. 'BlackHole 16ch')")
    p.add_argument("--out-dir", default=None)
    p.add_argument("--no-trim", action="store_true", help="diagnostic: Device Out's burst trim off (#375)")
    p.add_argument("--hold-ms", type=float, default=0.0, help="hold the GIL this long (pure Python) ...")
    p.add_argument("--hold-every", type=float, default=0.5, help="... every this many seconds")
    p.add_argument("--record-main", nargs=4, default=None, help=argparse.SUPPRESS)
    args = p.parse_args()
    if args.record_main:
        dev, ch, out, secs = args.record_main
        record_main(dev, int(ch), out, float(secs))
        return 0

    out_dir = Path(args.out_dir or Path(__file__).parent / "results")
    out_dir.mkdir(parents=True, exist_ok=True)
    tone = ROOT / f"tone-regress-{args.amp:g}.wav"
    write_tone(tone, args.amp)

    import logging

    try:
        from soak import _edge, _node, boot, new_graph  # the harness's helpers, as each commit has them
    except ImportError:  # before the soak harness (#345): the same helpers, here
        _edge, _node, boot, new_graph = _edge_, _node_, boot_, new_graph_

    logging.getLogger("haybale_audio").setLevel(logging.INFO)
    t0 = time.monotonic()
    boot()
    boot_s = time.monotonic() - t0
    from haybale_audio.nodes import device_out

    buffer_s = args.buffer_ms / 1000
    per_device = hasattr(device_out, "device_buffer")  # since the device manager (#302/#304)
    if per_device:
        device_out.device_buffer = lambda saved: buffer_s
    if args.python_callbacks:
        from haybale_audio.io import portaudio_system

        if hasattr(portaudio_system, "rt_library"):
            portaudio_system.rt_library = lambda: None

    if args.no_trim:
        from haybale_audio.io import device as io_device

        if hasattr(io_device, "MIN_AHEAD_SECONDS"):  # gone with the one buffer (#323)
            io_device.MIN_AHEAD_SECONDS = 1e6  # the trim never fires
    graph = new_graph("tone")
    begin = _node(graph, "haybale_core.nodes.events.begin_play_event", "BeginPlayEventNode", -200)
    player = _node(graph, f"{A}.file_player", "FilePlayerNode", 0)
    player.node.playback.loop = True
    event = _node(graph, f"{A}.audio_event", "AudioEventNode", 200)
    out = _node(graph, f"{A}.device_out", "DeviceOutNode", 400)
    out.node.output.device = args.device
    if not per_device:  # before: a setting of the node itself
        out.node.output.buffer_ms = int(args.buffer_ms)
    _edge(graph, begin, "exec", player, "start")
    _edge(graph, event, "listen_callback", player, "callbacks")
    _edge(graph, event, "block_ready", out, "write")
    _edge(graph, event, "audio", out, "audio")
    # the File Player's path: the project volume, as the studio stores it
    from haywire.core.volumes.value import VolumePath

    player.node.ports["path"].set_value(VolumePath("haywire-core:volume:project", tone.name))

    from haywire.core.execution.interpreter import Interpreter

    rec = None
    cap_file = out_dir / f"{args.name}.capture.npy"
    if args.capture:
        rec = subprocess.Popen(
            [
                sys.executable,
                __file__,
                "--name",
                "rec",
                "--record-main",
                args.capture,
                "0",
                str(cap_file),
                str(args.seconds + args.warmup + 2),
            ]
        )
        time.sleep(1.0)

    import threading

    stop_hold = threading.Event()

    import math

    def calibrate(ms: float) -> int:
        k = 1000
        while True:
            t = time.perf_counter()
            math.factorial(k)
            if (time.perf_counter() - t) * 1000 >= ms:
                return k
            k = int(k * 1.3)

    hold_k = calibrate(args.hold_ms) if args.hold_ms else 0

    def hold() -> None:
        while not stop_hold.wait(args.hold_every):
            math.factorial(hold_k)  # one C call: the GIL is held throughout

    if args.hold_ms:
        threading.Thread(target=hold, daemon=True).start()
    interp = Interpreter()
    interp.load_graph(graph)
    interp.start_execution()
    rows = []

    def sample() -> dict[str, Any]:
        o = getattr(out.node, "hb_output", None)
        row: dict[str, Any] = {"t": round(time.monotonic() - started, 1)}
        if o is None:
            return row
        fields = ("underruns", "late_writes", "dropped", "overruns", "queue_ms", "period_frames")
        fields += ("c_callback", "stalls", "late", "dropped_frames", "depth")
        for k in fields:
            try:
                row[k] = getattr(o, k)
            except Exception:
                pass
        try:  # the buffer PortAudio reports for the stream (before Lines: the output's own stream)
            line = getattr(o, "line", None)
            frames = line.device_frames if line is not None else o._stream.buffer_frames
            row["device_ms"] = round(frames / (o.sample_rate or 48000) * 1000, 1)
        except Exception:
            pass
        try:
            row["latency_ms"] = round(o.line.latency * 1000, 1)
        except Exception:
            pass
        try:  # the one buffer (#323): frames written and played, and the drift controller's trim
            row["written"] = o._written
            row["delivered"] = o.line._stream.delivered
            row["target"] = o.target_frames
            row["integral"] = round(o._drift._integral, 1)
        except Exception:
            pass
        try:  # latency that follows the load (#323 step 3): the controller, the rise and its cause
            row["integral"] = round(o._controller._integral, 4)
            row["raised"] = o.raised
            row["longest_gap_ms"] = round(o.longest_gap * 1000, 1)
            row["skipped_frames"] = o.skipped_frames
            if o.rise is not None:
                row["rise"] = {"gap_ms": round(o.rise.gap * 1000), "held_ms": round(o.rise.held * 1000)}
        except Exception:
            pass
        try:  # the one buffer (#323): the ring's target before the device's own period buffer
            row["device_ms"] = round(o.line.device_latency * 1000, 1)
            row["latency_ms"] = round(o.queue_ms + o.line.device_latency * 1000, 1)
        except Exception:
            pass
        try:
            row["status"] = device_out.status_text(o)
        except Exception:
            pass
        return row

    started = time.monotonic()
    try:
        time.sleep(args.warmup)
        base = sample()
        while time.monotonic() - started < args.warmup + args.seconds:
            time.sleep(args.sample_every)
            rows.append(sample())
    finally:
        stop_hold.set()
        final = sample()
        interp.stop_execution(timeout=15.0)
        interp.shutdown()
    status = {}
    try:
        status["player"] = player.node.value("status")
    except Exception:
        pass
    summary: dict[str, Any] = {
        "name": args.name,
        "args": vars(args),
        "boot_s": round(boot_s, 1),
        "final": final,
        "after_warmup": {
            k: (final.get(k, 0) or 0) - (base.get(k, 0) or 0)
            for k in ("underruns", "late_writes", "dropped", "overruns", "stalls", "late", "dropped_frames")
        },
        "player": status,
    }
    if rec is not None:
        rec.wait(timeout=60)
        x = np.load(cap_file)
        # skip the warmup in the capture too
        summary["capture"] = gaps(x[int(RATE * (args.warmup + 1)) :], args.amp)
    (out_dir / f"{args.name}.jsonl").write_text("\n".join(json.dumps(r, default=str) for r in rows))
    (out_dir / f"{args.name}.summary.json").write_text(json.dumps(summary, indent=1, default=str))
    print(json.dumps({k: v for k, v in summary.items() if k != "args"}, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
