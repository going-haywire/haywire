#!/usr/bin/env python3
"""The studio axis: a graph runs in the worktree's studio while browser tabs watch it.

# A command-line tool: it reports on stdout.
# ruff: noqa: T201

The graph is opened and started in the studio first (by hand, or through Farmhand's
``haybale-haystack_open_graph`` and ``_start_graph``: ``soak.py --save`` writes the graphs). This
script then, for ``--minutes``:

- opens ``--tabs`` headless Chromium tabs on the studio, signed in with a minted session cookie
  (``perf/pan-perf/session.py``), each showing the running graph (``--graph``, picked from the
  Haystack panel), so every status update the nodes post is rendered in every tab;
- with ``--meters``, opens the Audio Devices panel in the first tab and folds out the added
  devices' rows and presses *Listen*, so their meters stream (on System default: the microphone,
  metered, not recorded or played);
- samples the studio process's CPU and memory once a second (its pid from ``.haywire/studio.json``);
- runs the loopback (``probe.py``) for the latency.

Run it with the worktree's own environment (it has Playwright and haywire-studio)::

    uv run python workbench/playground/audio-soak/studio_soak.py --name studio-tabs4 --tabs 4 --minutes 10

The nodes' counters (Device In's ``lost``/``overflow``, Device Out's ``stalls``/``late``) are on
their status lines: read them through Farmhand (``haybale-graph-editor_inspect_node``, ``status``)
before and after.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

import psutil

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "workbench" / "playground" / "perf" / "pan-perf"))

from session import open_studio  # noqa: E402


def studio() -> tuple[int, str]:
    data = json.loads((ROOT / ".haywire" / "studio.json").read_text())
    return int(data["pid"]), str(data["url"])


# The studio's left bar at a 1600 x 1000 viewport: its buttons carry no text or test id to find them by.
VIEWPORT = {"width": 1600, "height": 1000}
HAYSTACK_BUTTON = (23, 116)
AUDIO_DEVICES_BUTTON = (23, 235)


def show_graph(page, graph: str) -> bool:
    """Show the running graph in this tab's canvas, from the Haystack panel; True if its nodes render."""
    page.set_viewport_size(VIEWPORT)
    page.wait_for_timeout(3000)
    page.mouse.click(*HAYSTACK_BUTTON)
    page.wait_for_timeout(1500)
    page.get_by_text(graph, exact=True).first.click(timeout=15_000)
    page.wait_for_timeout(4000)
    return page.get_by_text("Device In").count() > 0


def fold_out_meters(page) -> int:
    """Open the Audio Devices panel, fold out each added device's row and press *Listen*; return how many.

    A row's fold arrow sits left of the device's name; the panel lists added devices (System default
    first) and, under *Used by graphs, not added*, devices without meters.
    """
    page.mouse.click(*AUDIO_DEVICES_BUTTON)
    page.wait_for_timeout(2500)
    opened = 0
    for name in ("System default",):
        box = page.get_by_text(name, exact=True).first.bounding_box()
        if box is None:
            continue
        page.mouse.click(box["x"] - 26, box["y"] + box["height"] / 2)
        page.wait_for_timeout(1500)
        page.get_by_text("Listen", exact=True).first.click(timeout=10_000)  # opens the input: its meters
        page.wait_for_timeout(1500)
        opened += 1
    return opened


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--name", required=True)
    p.add_argument("--tabs", type=int, default=1)
    p.add_argument("--minutes", type=float, default=5)
    p.add_argument("--meters", action="store_true")
    p.add_argument(
        "--graph", default="soak_loop_64ch", help="the running graph's name in the Haystack panel"
    )
    p.add_argument("--loop-device", default="BlackHole 16ch")
    p.add_argument("--ref-ch", type=int, default=15)
    p.add_argument("--cap-ch", type=int, default=0)
    p.add_argument("--no-loopback", action="store_true")
    a = p.parse_args()
    out = HERE / "results"
    out.mkdir(exist_ok=True)
    pid, url = studio()
    proc = psutil.Process(pid)
    proc.cpu_percent(None)
    loop = None
    if not a.no_loopback:
        cmd = [sys.executable, str(HERE / "probe.py"), "--device", a.loop_device, "--ref", str(a.ref_ch)]
        cmd += ["--cap", str(a.cap_ch), "--out", str(out / f"{a.name}.loopback.jsonl")]
        loop = subprocess.Popen(cmd)
    from playwright.sync_api import sync_playwright

    rows = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        pages = []
        shown = 0
        for _ in range(a.tabs):
            _, page = open_studio(browser, url, engine="chromium")
            try:
                shown += show_graph(page, a.graph)
            except Exception as exc:  # the studio's markup is not a contract: say so and go on
                print(f"graph not shown: {exc!r}"[:300])
            pages.append(page)
        opened = None
        if a.meters and pages:
            try:
                opened = fold_out_meters(pages[0])
            except Exception as exc:  # the editor's markup is not a contract: say so and go on
                opened = f"meters not opened: {exc!r}"[:300]
        started = time.monotonic()
        with (out / f"{a.name}.studio.jsonl").open("w") as f:
            f.write(
                json.dumps(
                    {"event": "start", "tabs": a.tabs, "graph_shown": shown, "meters": opened, "pid": pid}
                )
                + "\n"
            )
            while time.monotonic() - started < a.minutes * 60:
                time.sleep(1)
                row = {
                    "t": round(time.monotonic() - started, 1),
                    "mono": time.monotonic(),
                    "cpu_pct": proc.cpu_percent(None),
                    "rss_mb": round(proc.memory_info().rss / 2**20, 1),
                    "threads": proc.num_threads(),
                }
                rows.append(row)
                f.write(json.dumps(row) + "\n")
                f.flush()
        browser.close()
    if loop is not None:
        loop.terminate()
        loop.wait(timeout=10)
    lb = [json.loads(x) for x in (out / f"{a.name}.loopback.jsonl").read_text().splitlines()] if loop else []
    totals = lb[-1].get("totals") if lb else None
    cpu = [r["cpu_pct"] for r in rows[5:]]
    summary = {
        "name": a.name,
        "tabs": a.tabs,
        "graph_shown": shown,
        "meters": opened,
        "minutes": a.minutes,
        "studio_cpu_mean_pct": round(sum(cpu) / len(cpu), 1) if cpu else None,
        "studio_cpu_max_pct": max(cpu) if cpu else None,
        "studio_rss_first_mb": rows[0]["rss_mb"] if rows else None,
        "studio_rss_last_mb": rows[-1]["rss_mb"] if rows else None,
        "loopback": totals,
    }
    (out / f"{a.name}.summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
