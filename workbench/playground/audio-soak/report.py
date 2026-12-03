#!/usr/bin/env python3
"""Read a long soak run's series: memory growth, the FIFO and the drift controller, latency over time.

# A command-line tool: it reports on stdout.
# ruff: noqa: T201

    python3 workbench/playground/audio-soak/report.py dur-3.12 drift-3.12

Prints, per run, a markdown row of the totals and the trends (memory slope after the first five
minutes, the depth's range per ten minutes, the drift integral's range, latency per ten minutes).
``--plot out.png`` also draws the series, when matplotlib is there.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import numpy as np

RESULTS = Path(__file__).resolve().parent / "results"


def series(name: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    rows = [json.loads(x) for x in (RESULTS / f"{name}.jsonl").read_text().splitlines() if x.strip()]
    samples = [r for r in rows if "rss_mb" in r]
    events = [r for r in rows if "event" in r]
    summary_path = RESULTS / f"{name}.summary.json"
    summary = json.loads(summary_path.read_text()) if summary_path.exists() else {}
    return samples, events, summary


def slope_mb_per_h(samples: list[dict[str, Any]], after_s: float = 300) -> float | None:
    pts = [(r["t"], r["rss_mb"]) for r in samples if r["t"] >= after_s]
    if len(pts) < 10:
        return None
    t, m = np.array(pts).T
    return float(np.polyfit(t / 3600, m, 1)[0])


def per_window(samples: list[dict[str, Any]], key: str, window_s: float = 600) -> list[str]:
    out = []
    end = samples[-1]["t"] if samples else 0
    start = 0.0
    while start < end:
        vals = [r[key] for r in samples if start <= r["t"] < start + window_s and r.get(key) is not None]
        if vals:
            out.append(f"{np.min(vals):.0f}–{np.max(vals):.0f}")
        start += window_s
    return out


def report(name: str) -> dict[str, Any]:
    samples, events, summary = series(name)
    last = samples[-1] if samples else {}
    dur = [r["cb_dur_us"]["max"] for r in samples if r.get("cb_dur_us", {}).get("n")]
    gaps = [r["cb_gap_ms"]["max"] for r in samples if r.get("cb_gap_ms", {}).get("n")]
    lags = [r["cb_lag_ms"]["max"] for r in samples if r.get("cb_lag_ms", {}).get("n")]
    gil = [r["gil_wait_ms"]["max"] for r in samples if r.get("gil_wait_ms", {}).get("n")]
    lat = [r["latency_ms"] for r in samples if r.get("latency_ms") is not None]
    cpu = [r["cpu_pct"] for r in samples if r["t"] > 10]
    return {
        "run": name,
        "minutes": round((last.get("t") or 0) / 60, 1),
        "lost": last.get("in_lost"),
        "overflow": last.get("in_overflows"),
        "stalls": last.get("out_stalls"),
        "late": last.get("out_late"),
        "overrun_frames": last.get("out_overrun_frames"),
        "rss_first_mb": samples[0]["rss_mb"] if samples else None,
        "rss_last_mb": last.get("rss_mb"),
        "rss_slope_mb_h": round(slope_mb_per_h(samples) or 0, 2),
        "cpu_mean_pct": round(float(np.mean(cpu)), 1) if cpu else None,
        "cb_max_us": round(max(dur), 0) if dur else None,
        "cb_p99_us_total": round(summary.get("callback", {}).get("cb_dur_us", {}).get("p99", 0)),
        "gap_max_ms": round(max(gaps), 1) if gaps else None,
        "lag_max_ms": round(max(lags), 1) if lags else None,
        "gil_max_ms": round(max(gil), 1) if gil else None,
        "depth_per_10min": per_window(samples, "out_depth"),
        "queue_ms_per_10min": per_window(samples, "out_queue_ms"),
        "drift_integral_per_10min": per_window(samples, "drift_integral"),
        "latency_ms_per_10min": per_window(samples, "latency_ms"),
        "latency_ms_p50_all": round(float(np.median(lat)), 1) if lat else None,
        "stall_times_s": [
            r["t"]
            for a, r in zip(samples, samples[1:], strict=False)
            if r.get("out_stalls", 0) > a.get("out_stalls", 0)
        ][:20],
        "late_times_s": [
            r["t"]
            for a, r in zip(samples, samples[1:], strict=False)
            if r.get("out_late", 0) > a.get("out_late", 0)
        ][:20],
        "events": len(events),
        "stop_s": summary.get("stop_s"),
    }


def plot(names: list[str], path: str) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(4, 1, figsize=(10, 11), sharex=True)
    for name in names:
        samples, _, _ = series(name)
        t = [r["t"] / 60 for r in samples]
        axes[0].plot(t, [r["rss_mb"] for r in samples], label=name)
        axes[1].plot(t, [r.get("out_queue_ms") for r in samples], label=name, lw=0.6)
        axes[2].plot(t, [r.get("drift_integral") for r in samples], label=name, lw=0.8)
        axes[3].plot(t, [r.get("latency_ms") for r in samples], label=name, lw=0.8)
    for ax, title in zip(
        axes, ("RSS (MB)", "Device Out queue (ms)", "drift integral", "latency (ms)"), strict=False
    ):
        ax.set_ylabel(title)
        ax.grid(alpha=0.3)
        ax.legend(fontsize=7)
    axes[-1].set_xlabel("minutes")
    fig.tight_layout()
    fig.savefig(path, dpi=110)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("runs", nargs="+")
    p.add_argument("--plot")
    a = p.parse_args()
    for name in a.runs:
        print(json.dumps(report(name), indent=1))
    if a.plot:
        plot(a.runs, a.plot)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
