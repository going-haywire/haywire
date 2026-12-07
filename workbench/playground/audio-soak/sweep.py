#!/usr/bin/env python3
"""Run one axis of the soak: a named plan of ``soak.py`` runs, one after the other, and a table of them.

# A command-line tool: it reports on stdout.
# ruff: noqa: T201

    PY=.haywire/soak-env-3.12/bin/python
    $PY workbench/playground/audio-soak/sweep.py blocks --minutes 1
    $PY workbench/playground/audio-soak/sweep.py --list

Each run is ``soak.py --name <plan>-<step> <the step's flags> --minutes M``; the table goes to
``results/<plan>.md`` (and a row per run to ``results/<plan>.csv``), written after every run, so a
sweep cut short keeps what it measured. ``--only`` runs the steps whose name contains the text.
Plans whose steps carry ``--minutes`` of their own ignore ``--minutes``.
"""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results"


def _blocks() -> list[tuple[str, list[str]]]:
    steps = []
    for b in (256, 128, 64, 32):
        size = ["--block", str(b), "--line-block", str(b), "--chunk", str(b)]
        for prefill in (8, 4, 2, 1):
            steps.append((f"b{b}-p{prefill}-buf20", [*size, "--prefill", str(prefill), "--buffer-ms", "20"]))
        for buf in (10, 5, 1):
            steps.append((f"b{b}-p4-buf{buf}", [*size, "--prefill", "4", "--buffer-ms", str(buf)]))
    return steps


PLANS: dict[str, list[tuple[str, list[str]]]] = {
    # Block size and the ring: Device In's Block Size, the input callback's block (LINE_BLOCK) and the
    # output write (CHUNK_FRAMES) together; Prefill and the Device Buffer shrink until it clicks.
    "blocks": _blocks(),
    # The ring at the default block of 256, Prefill against the Device Buffer, without the others.
    "ring": [
        (f"p{p}-buf{b}", ["--prefill", str(p), "--buffer-ms", str(b)])
        for b in (300, 20, 5)
        for p in (8, 4, 2, 1)
    ],
    # Device Out's real latency against its Device Buffer (#342), on one device for both directions,
    # so the input's gap when the output opens (#343) shows in `missed_ms`.
    "latency": [(f"buf{b}", ["--prefill", "4", "--buffer-ms", str(b)]) for b in (300, 100, 50, 20, 10, 5)],
    # Load in the graph.
    "load": [
        ("base", []),
        ("chain10", ["--chain", "10"]),
        ("chain50", ["--chain", "50"]),
        ("chain200", ["--chain", "200"]),
        ("subs4", ["--subscribers", "4", "--chain", "2"]),
        ("subs16", ["--subscribers", "16", "--chain", "2"]),
        ("subs32", ["--subscribers", "32", "--chain", "2"]),
        ("outs4", ["--subscribers", "4", "--outs-per-subscriber"]),
        ("dsp512", ["--chain", "1", "--dsp-taps", "512"]),
        ("dsp4096", ["--chain", "1", "--dsp-taps", "4096"]),
        ("dsp16384", ["--chain", "1", "--dsp-taps", "16384"]),
        ("slow1ms", ["--chain", "1", "--slow-us", "1000"]),
        ("slow3ms", ["--chain", "1", "--slow-us", "3000"]),
        ("slow5ms", ["--chain", "1", "--slow-us", "5000"]),
        ("slow6ms", ["--chain", "1", "--slow-us", "6000"]),
    ],
    # GIL pressure from other threads of the same process.
    "gil": [
        ("base", []),
        ("hog5", ["--hog-ms", "5", "--hog-every", "1"]),
        ("hog20", ["--hog-ms", "20", "--hog-every", "1"]),
        ("hog50", ["--hog-ms", "50", "--hog-every", "1"]),
        ("hog100", ["--hog-ms", "100", "--hog-every", "1"]),
        ("hog200", ["--hog-ms", "200", "--hog-every", "2"]),
        ("hog500", ["--hog-ms", "500", "--hog-every", "3"]),
        ("gc2M", ["--gc-every", "2", "--gc-objects", "2000000"]),
        ("gc10M", ["--gc-every", "3", "--gc-objects", "10000000"]),
        ("busy2", ["--busy-threads", "2"]),
        ("busy8", ["--busy-threads", "8"]),
        ("imports", ["--imports", "torch,scipy.signal,sklearn,pandas,transformers", "--import-after", "3"]),
        (
            "hog50-b64",
            [
                "--hog-ms",
                "50",
                "--hog-every",
                "1",
                "--block",
                "64",
                "--line-block",
                "64",
                "--chunk",
                "64",
                "--prefill",
                "4",
            ],
        ),
    ],
    # Streams: channels and devices.
    "streams": [
        ("ch16", []),
        (
            "ch64",
            [
                "--in-device",
                "BlackHole 64ch",
                "--in-channels",
                "64-64",
                "--out-device",
                "BlackHole 64ch",
                "--loop-device",
                "BlackHole 64ch",
                "--ref-ch",
                "63",
            ],
        ),
        (
            "ch64-all",
            [
                "--in-device",
                "BlackHole 64ch",
                "--in-channels",
                "All device channels",
                "--out-device",
                "BlackHole 16ch",
            ],
        ),
        ("ins4-same", ["--devices-in", "4"]),
        ("ins3-other", ["--devices-in", "3", "--extra-in-device", "BlackHole 64ch"]),
        ("in-mic-out-bh", ["--in-device", "MacBook Pro Microphone", "--in-channels", "All device channels"]),
    ],
    # Churn: start and stop, edits while running.
    "churn": [
        # Input and output on two devices, so the input's stop when an output opens on its device
        # (#343) does not hide what churn does; then the same device once, to count #343 per start.
        (
            "cycles50",
            [
                "--cycles",
                "50",
                "--on-s",
                "3",
                "--off-s",
                "0.2",
                "--out-device",
                "MacBook Pro Speakers",
                "--max-in-peak",
                "0.0005",
            ],
        ),
        (
            "cycles50-fast",
            [
                "--cycles",
                "50",
                "--on-s",
                "1",
                "--off-s",
                "0.05",
                "--out-device",
                "MacBook Pro Speakers",
                "--max-in-peak",
                "0.0005",
            ],
        ),
        ("cycles20-samedevice", ["--cycles", "20", "--on-s", "5", "--off-s", "0.2"]),
        (
            "edits",
            ["--edit-every", "0.5", "--out-device", "MacBook Pro Speakers", "--max-in-peak", "0.0005"],
        ),
        (
            "edits-fast",
            ["--edit-every", "0.05", "--out-device", "MacBook Pro Speakers", "--max-in-peak", "0.0005"],
        ),
    ],
    # Speech to text in the same process.
    "speech": [
        ("speech", ["--graph", "speech", "--minutes", "5"]),
        (
            "speech-b64",
            [
                "--graph",
                "speech",
                "--minutes",
                "3",
                "--block",
                "64",
                "--line-block",
                "64",
                "--chunk",
                "64",
                "--prefill",
                "4",
            ],
        ),
    ],
}

COLUMNS = [
    "step",
    "path",
    "out_path",
    "lost",
    "overflow",
    "stalls",
    "late",
    "in_short_pct",
    "in_missed_pct",
    "lat_p50_ms",
    "lat_max_ms",
    "out_ms",
    "missed_ms",
    "clicks",
    "cb_p50_us",
    "cb_p99_us",
    "cb_max_us",
    "gap_max_ms",
    "ring_hw_ms",
    "ring_dropped",
    "gil_max_ms",
    "cpu_pct",
    "rss_mb",
    "queue_ms",
    "period",
    "in_block",
    "note",
]


def row_of(step: str, summary: dict[str, Any], jsonl: Path) -> dict[str, Any]:
    aw = summary.get("after_warmup", {})
    cb = summary.get("callback", {})
    lb = summary.get("loopback", {}) or {}
    lat = lb.get("latency_ms", {}) or {}
    final = summary.get("final", {})
    rows = [json.loads(x) for x in jsonl.read_text().splitlines() if x.strip()] if jsonl.exists() else []
    samples = [r for r in rows if "rss_mb" in r and r["t"] > summary["args"].get("warmup", 3)]
    cpu = sum(r["cpu_pct"] for r in samples) / len(samples) if samples else None
    note = []
    if "churn" in summary:
        c = summary["churn"]
        note.append(
            f"cycles {c['cycles']}, hangs {c['hangs']}, silent starts {c['silent_starts']}, "
            f"dead inputs {c.get('dead_inputs')}, "
            f"stop max {max(c['stop_s'] or [0]):.2f} s"
        )
    if "edits" in summary:
        note.append(f"edits {summary['edits']['done']}, errors {len(summary['edits']['errors'])}")
    if "speech" in summary:
        s = summary["speech"]
        note.append(
            f"speech {s['texts']}/{s['utterances']}, end→text median {s['median_end_to_text_s']} s, "
            f"max {s['max_end_to_text_s']} s"
        )
    if lb.get("error"):
        note.append("loopback error")
    events = [r for r in rows if r.get("event") in ("hog", "gc", "import")]
    if events:
        worst = max(events, key=lambda r: r.get("ms", 0))
        note.append(f"{len(events)} {worst['event']}s, worst {worst.get('ms')} ms")
    sent, back = lb.get("clicks_sent"), lb.get("clicks_back")
    short = in_short_pct(summary, rows)
    # What Device In's own count (`missed`, #344) says over the same window, for comparison; the rows
    # after the graph stopped read 0.
    counted = [r for r in rows if "in_missed" in r and r.get("in_block") and r["t"] > 10]
    missed_pct: Any = ""
    if len(counted) > 1:
        seconds = counted[-1]["t"] - counted[0]["t"]
        rate = summary.get("args", {}).get("rate", 48000)
        missed_pct = round(100 * (counted[-1]["in_missed"] - counted[0]["in_missed"]) / (seconds * rate), 1)
    paths = cb.get("paths") or []
    rt = cb.get("rt") or {}
    c_path = "c" in paths
    return {
        "step": step,
        # The input callback's path: C (haywire-audiocore, #323), or Python's on PortAudio or JACK.
        "path": "C" if c_path else ("Python" if paths else ""),
        # The output's path (#323 slice 3); runs before it played through Python's blocking stream.
        "out_path": final.get("out_path") or "",
        "lost": aw.get("in_lost"),
        "overflow": aw.get("in_overflows"),
        "stalls": aw.get("out_stalls"),
        "late": aw.get("out_late"),
        "in_short_pct": short,
        "in_missed_pct": missed_pct,
        "lat_p50_ms": round(lat["p50"], 1) if lat.get("p50") is not None else "",
        "lat_max_ms": round(lat["max"], 1) if lat.get("max") is not None else "",
        # Device Out's latency as PortAudio reports it, and the input Device In missed over the whole
        # run, warm-up included (#343's gap when the output opens).
        "out_ms": round(1000 * final["out_device_frames"] / rate_of(summary), 1)
        if final.get("out_device_frames")
        else "",
        "missed_ms": round(1000 * final["in_missed"] / rate_of(summary)) if "in_missed" in final else "",
        "clicks": f"{back}/{sent}" if sent is not None else "",
        # The C callback keeps only its maxima: no percentiles on that path.
        "cb_p50_us": "" if c_path else round(cb.get("cb_dur_us", {}).get("p50", 0)),
        "cb_p99_us": "" if c_path else round(cb.get("cb_dur_us", {}).get("p99", 0)),
        "cb_max_us": round(rt.get("cb_max_us", 0), 1)
        if c_path
        else round(cb.get("cb_dur_us", {}).get("max", 0)),
        "gap_max_ms": round(
            rt.get("cb_gap_max_ms", 0) if c_path else cb.get("cb_gap_ms", {}).get("max", 0), 1
        ),
        "ring_hw_ms": round(rt["ring_hw_ms"], 1) if c_path and "ring_hw_ms" in rt else "",
        "ring_dropped": rt.get("ring_dropped", "") if c_path else "",
        "gil_max_ms": summary.get("gil_wait_max_ms"),
        "cpu_pct": round(cpu, 1) if cpu is not None else "",
        "rss_mb": samples[-1]["rss_mb"] if samples else "",
        "queue_ms": final.get("out_queue_ms"),
        "period": final.get("out_period"),
        "in_block": final.get("in_block"),
        "note": "; ".join(note),
    }


def in_short_pct(summary: dict[str, Any], rows: list[dict[str, Any]]) -> Any:
    """Input that never reached Python, in percent: after 10 s, against the Line's sample rate.

    Counted as the frames that reached ``InputLine._on_audio`` (``line_frames``), the same on the
    PortAudio and the JACK path, per Line. Results from before that count (no ``line_frames``) fall
    back to callbacks times frames per call, as the macOS soak of 2026-12-04 measured it; the two
    agree on PortAudio, where each callback hands the Line one block. Device In's lost and overflow
    stay 0 for this input (#344).
    """
    if summary.get("args", {}).get("graph") == "speech":
        return ""
    counted = [r for r in rows if "line_frames" in r and r["t"] > 10]
    if len(counted) > 1:
        seconds = counted[-1]["t"] - counted[0]["t"]
        frames = sum(r["line_frames"] for r in counted[1:])
        rate = counted[-1].get("line_rate") or rate_of(summary)
        lines = max(r.get("line_count") or 1 for r in counted)
        return round(100 * (1 - frames / (seconds * rate * lines)), 1)
    probed = [r for r in rows if "cb_dur_us" in r and r["t"] > 10]
    if len(probed) > 1:
        calls = sum(r["cb_dur_us"]["n"] for r in probed[1:])
        seconds = probed[-1]["t"] - probed[0]["t"]
        frames = max(summary.get("callback", {}).get("frames_per_call") or [256])
        return round(100 * (1 - calls / seconds * frames / rate_of(summary)), 1)
    return ""


def rate_of(summary: dict[str, Any]) -> int:
    return int(summary.get("args", {}).get("rate", 48000))


def write_table(plan: str, rows: list[dict[str, Any]], header: str) -> None:
    md = [header, "", "| " + " | ".join(COLUMNS) + " |", "|" + "---|" * len(COLUMNS)]
    md += ["| " + " | ".join(str(r.get(c, "")) for c in COLUMNS) + " |" for r in rows]
    (RESULTS / f"{plan}.md").write_text("\n".join(md) + "\n")
    with (RESULTS / f"{plan}.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("plan", nargs="?")
    p.add_argument("--minutes", type=float, default=1.0)
    p.add_argument("--only", default="")
    p.add_argument("--tag", default="", help="suffix of the plan's result names (e.g. the Python version)")
    p.add_argument("--list", action="store_true")
    p.add_argument(
        "--retable", action="store_true", help="rebuild the plan's table from its results, run nothing"
    )
    a, extra = p.parse_known_args()  # anything else goes to every soak.py run
    if a.list or not a.plan:
        for name, steps in PLANS.items():
            print(f"{name}: {', '.join(s for s, _ in steps)}")
        return 0
    extra = [x for x in extra if x != "--"]
    plan_name = f"{a.plan}{'-' + a.tag if a.tag else ''}"
    RESULTS.mkdir(exist_ok=True)
    rows: list[dict[str, Any]] = []
    header = (
        f"# {plan_name}\n\nPython {sys.version.split()[0]}, {time.strftime('%Y-%m-%d %H:%M')}, "
        f"{a.minutes} min a run unless the step says, extra flags: `{' '.join(extra)}`"
    )
    if a.retable:
        for step, _ in PLANS[a.plan]:
            summary_path = RESULTS / f"{plan_name}-{step}.summary.json"
            if summary_path.exists():
                rows.append(
                    row_of(step, json.loads(summary_path.read_text()), RESULTS / f"{plan_name}-{step}.jsonl")
                )
        old = (
            (RESULTS / f"{plan_name}.md").read_text().split("\n\n|")[0]
            if (RESULTS / f"{plan_name}.md").exists()
            else header
        )
        write_table(plan_name, rows, old)
        return 0
    for step, flags in PLANS[a.plan]:
        if a.only and a.only not in step:
            continue
        name = f"{plan_name}-{step}"
        minutes = [] if "--minutes" in flags else ["--minutes", str(a.minutes)]
        # The loopback measures one device: none when the graph plays on another, or is the speech one.
        latency = [] if "--graph" in flags or "--out-device" in [*flags, *extra] else ["--latency"]
        cmd = [sys.executable, str(HERE / "soak.py"), "--name", name, *minutes, *latency, *flags, *extra]
        print(f"== {name}: {' '.join(flags)}", flush=True)
        t0 = time.monotonic()
        (RESULTS / f"{name}.summary.json").unlink(missing_ok=True)  # an older run's, of the same name
        # A run that hangs (a stop that never returns) is killed, and the sweep goes on.
        own = [float(flags[flags.index("--minutes") + 1])] if "--minutes" in flags else []
        timeout = max(15 * 60, 60 * 3 * (own or [a.minutes])[0])
        returncode: Any
        with (RESULTS / f"{name}.log").open("w") as log:
            try:
                returncode = subprocess.run(
                    cmd, stdout=log, stderr=subprocess.STDOUT, timeout=timeout
                ).returncode
            except subprocess.TimeoutExpired:
                returncode = f"none: killed after {timeout:.0f} s"
        summary_path = RESULTS / f"{name}.summary.json"
        if not summary_path.exists():
            rows.append(
                {
                    "step": step,
                    "note": f"FAILED exit {returncode} after {time.monotonic() - t0:.0f} s (see {name}.log)",
                }
            )
        else:
            rows.append(row_of(step, json.loads(summary_path.read_text()), RESULTS / f"{name}.jsonl"))
            if returncode != 0:  # measured in full, then failed on its way out: the row stands, noted
                rows[-1]["note"] = "; ".join(
                    x for x in (rows[-1]["note"], f"exit {returncode} after the summary") if x
                )
        print(
            "   ",
            {
                k: rows[-1].get(k)
                for k in (
                    "lost",
                    "overflow",
                    "stalls",
                    "late",
                    "lat_p50_ms",
                    "cb_p99_us",
                    "gap_max_ms",
                    "note",
                )
            },
            flush=True,
        )
        write_table(plan_name, rows, header)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
