"""Spike for issue #379: is a studio scene captured through the browser harness byte-identical twice?

Starts the harness app (``tests/ui/harness/app.py``) on a port of its own, captures one scene in
fresh Chromium contexts, restarts the harness and captures again, then compares the PNGs by
hash and, when they differ, by pixel. Prints a report and writes the images next to it.

    uv run python workbench/playground/ui-by-script/capture_twice.py [--scene /graph-slot?edges=4]
        [--per-server 3] [--servers 2] [--scale 2] [--out DIR] [--no-determinism] [--element SELECTOR]

``--no-determinism`` drops the waits and capture options the plan proposes (canvas settled,
fonts loaded, animations off, caret hidden), to show what they buy.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import requests
from PIL import Image, ImageChops
from playwright.sync_api import Browser, sync_playwright

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT))

from tests.ui.harness.nav import goto_ready, next_frames, wait_for_canvas_settled  # noqa: E402
from tests.ui.harness.ports import harness_port  # noqa: E402

VIEWPORT = {"width": 1280, "height": 800}


@dataclass
class Capture:
    """One screenshot and what it cost."""

    server: int
    index: int
    path: Path
    sha256: str
    bytes: int
    seconds: float
    external_requests: list[str] = field(default_factory=list)


def start_harness(port: int) -> tuple[subprocess.Popen, float]:
    """Start the harness on ``port`` and return the process and the seconds until ``/status`` answered."""
    env = {k: v for k, v in os.environ.items() if k != "PYTEST_CURRENT_TEST"}
    env["HAYWIRE_HARNESS_PORT"] = str(port)
    began = time.monotonic()
    proc = subprocess.Popen(
        ["uv", "run", "python", "tests/ui/harness/app.py"],
        cwd=REPO_ROOT,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    deadline = began + 90
    while time.monotonic() < deadline:
        try:
            if requests.get(f"http://localhost:{port}/status", timeout=1).status_code == 200:
                return proc, time.monotonic() - began
        except requests.RequestException:
            pass
        time.sleep(0.2)
    proc.terminate()
    raise RuntimeError("harness did not start within 90 s")


def capture(
    browser: Browser, url: str, out: Path, scale: float, determinism: bool, element: str | None
) -> tuple[float, list[str]]:
    """Capture ``url`` into ``out`` in a fresh context; return seconds taken and non-local requests."""
    began = time.monotonic()
    context = browser.new_context(
        viewport=VIEWPORT,
        device_scale_factor=scale,
        color_scheme="dark",
        reduced_motion="reduce" if determinism else "no-preference",
        locale="en-US",
        timezone_id="UTC",
    )
    external: list[str] = []
    page = context.new_page()
    page.on(
        "request",
        lambda r: external.append(r.url)
        if "localhost" not in r.url and not r.url.startswith("data:")
        else None,
    )
    goto_ready(page, url)
    if determinism:
        wait_for_canvas_settled(page)
        page.evaluate("() => document.fonts.ready.then(() => true)")
        next_frames(page, 2)
    target = page.locator(element) if element else page
    if determinism:
        target.screenshot(path=str(out), animations="disabled", caret="hide")
    else:
        target.screenshot(path=str(out))
    context.close()
    return time.monotonic() - began, external


def sha256(path: Path) -> str:
    """The file's SHA-256, hex."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pixel_diff(a: Path, b: Path) -> str:
    """How two PNGs differ: size, count of differing pixels and their bounding box."""
    ia, ib = Image.open(a).convert("RGB"), Image.open(b).convert("RGB")
    if ia.size != ib.size:
        return f"sizes differ: {ia.size} vs {ib.size}"
    diff = ImageChops.difference(ia, ib)
    box = diff.getbbox()
    if box is None:
        return "pixels identical (encoding differs)"
    changed = sum(1 for px in diff.get_flattened_data() if px != (0, 0, 0))
    total = ia.size[0] * ia.size[1]
    return f"{changed} of {total} pixels differ ({100 * changed / total:.3f} %), box {box}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--scene", default="/graph-slot?edges=4")
    parser.add_argument("--per-server", type=int, default=3)
    parser.add_argument("--servers", type=int, default=2)
    parser.add_argument("--scale", type=float, default=2.0)
    parser.add_argument("--out", type=Path, default=Path(__file__).resolve().parent / "out")
    parser.add_argument("--no-determinism", action="store_true")
    parser.add_argument(
        "--element", default=None, help="CSS selector of the element to capture; the page if omitted"
    )
    args = parser.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    # The last port of this checkout's block, clear of the xdist workers a browser-tier run uses.
    port = harness_port(REPO_ROOT, "gw19")
    url = f"http://localhost:{port}{args.scene}"
    determinism = not args.no_determinism
    captures: list[Capture] = []
    starts: list[float] = []

    with sync_playwright() as pw:
        launched = time.monotonic()
        browser = pw.chromium.launch()
        launch_s = time.monotonic() - launched
        for server in range(1, args.servers + 1):
            proc, start_s = start_harness(port)
            starts.append(start_s)
            try:
                for index in range(1, args.per_server + 1):
                    path = args.out / f"s{server}-c{index}.png"
                    seconds, external = capture(browser, url, path, args.scale, determinism, args.element)
                    captures.append(
                        Capture(server, index, path, sha256(path), path.stat().st_size, seconds, external)
                    )
            finally:
                proc.terminate()
                proc.wait(timeout=10)
        browser.close()

    first = captures[0]
    print(
        f"scene {args.scene}  viewport {VIEWPORT['width']}x{VIEWPORT['height']} @{args.scale}x  "
        f"determinism {'on' if determinism else 'off'}"
    )
    print(f"chromium launch {launch_s:.2f} s; harness start " + ", ".join(f"{s:.1f} s" for s in starts))
    for c in captures:
        same = "identical" if c.sha256 == first.sha256 else pixel_diff(first.path, c.path)
        print(
            f"  server {c.server} capture {c.index}: {c.seconds:.2f} s  {c.bytes / 1024:.0f} KiB  "
            f"{c.sha256[:12]}  vs first: {same}"
        )
        if c.external_requests:
            print(f"    non-local requests: {c.external_requests}")
    distinct = len({c.sha256 for c in captures})
    warm = [c.seconds for c in captures if c.index > 1]
    cold = [c.seconds for c in captures if c.index == 1]
    print(f"distinct images: {distinct} of {len(captures)}")
    print(
        f"capture time: first per server {sum(cold) / len(cold):.2f} s, later {sum(warm) / max(len(warm), 1):.2f} s"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
