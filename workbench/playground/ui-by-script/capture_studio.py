"""Spike for issue #379: capture a running studio's page several times and compare the PNGs.

The studio, unlike a harness page, stamps no "synced" marker, so this waits for the shell's
slots, the network to go idle, the canvas transform (if any) to hold still and the fonts.

    uv run python workbench/playground/ui-by-script/capture_studio.py http://127.0.0.1:8131 \
        [--times 4] [--scale 2] [--out DIR] [--label NAME] [--hide-text "Session: "] [--open hello]
"""

from __future__ import annotations

import argparse
import hashlib
import sys
import time
from pathlib import Path

from capture_twice import VIEWPORT, pixel_diff
from playwright.sync_api import sync_playwright

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT))

from tests.ui.harness.nav import next_frames, wait_for_canvas_settled  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("url")
    parser.add_argument("--times", type=int, default=4)
    parser.add_argument("--scale", type=float, default=2.0)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--label", default="studio")
    parser.add_argument(
        "--hide-text", action="append", default=[], help="hide leaf elements whose text starts with this (repeatable)"
    )
    parser.add_argument("--open", default=None, help="open this haystack entry in the graph editor before capturing")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    rows = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for index in range(1, args.times + 1):
            began = time.monotonic()
            context = browser.new_context(
                viewport=VIEWPORT,
                device_scale_factor=args.scale,
                reduced_motion="reduce",
                locale="en-US",
                timezone_id="UTC",
            )
            external: list[str] = []
            page = context.new_page()
            page.on(
                "request",
                lambda r: external.append(r.url)
                if "127.0.0.1" not in r.url and "localhost" not in r.url and not r.url.startswith("data:")
                else None,
            )
            page.goto(args.url, wait_until="networkidle")
            page.wait_for_selector("[data-hw-slot]")
            if args.open:
                # A graph Farmhand created is in the haystack but open in no session: open it from
                # the Haystack editor (the left rail's second icon; it has no stable selector).
                page.mouse.click(24, 116)
                page.get_by_text(args.open, exact=True).click()
                page.wait_for_selector(".zoom-pan-content .node-card")
                # Park the mouse where it hovers nothing, or a tooltip lands in the picture.
                page.mouse.move(640, 799)
            wait_for_canvas_settled(page)
            page.evaluate("() => document.fonts.ready.then(() => true)")
            for prefix in args.hide_text:
                page.evaluate(
                    """(prefix) => document.querySelectorAll('body *').forEach(e => {
                        if (!e.children.length && e.textContent.startsWith(prefix)) e.style.visibility = 'hidden';
                    })""",
                    prefix,
                )
            next_frames(page, 2)
            path = args.out / f"{args.label}-{index}.png"
            page.screenshot(path=str(path), animations="disabled", caret="hide")
            context.close()
            rows.append((index, time.monotonic() - began, path, external))
        browser.close()

    first = rows[0][2]
    digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()  # noqa: E731
    print(f"{args.label}: {args.url}  viewport {VIEWPORT['width']}x{VIEWPORT['height']} @{args.scale}x")
    for index, seconds, path, external in rows:
        same = "identical" if digest(path) == digest(first) else pixel_diff(first, path)
        print(
            f"  capture {index}: {seconds:.2f} s  {path.stat().st_size / 1024:.0f} KiB  {digest(path)[:12]}  vs first: {same}"
        )
        if external:
            print(f"    non-local requests: {sorted(set(external))}")
    print(f"distinct images: {len({digest(r[2]) for r in rows})} of {len(rows)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
