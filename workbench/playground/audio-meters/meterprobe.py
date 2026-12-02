"""Measure the Audio Devices editor's meters in a running studio (slice 5 of the device manager).

Opens this worktree's studio in a browser signed in as the first admin, optionally opens a graph
from the haystack sidebar, opens Audio Devices, folds out System default and listens to its
input, then over ``--seconds`` records:

- the NiceGUI websocket messages the page receives per second (each one re-renders the page);
- the meters route's bytes and frames;
- the worst gaps between animation frames and the long tasks (main thread busy > 50 ms).

Each run is measured twice, fold-out closed and open, so the meters' own cost is the
difference. ``.insights/project_browser_rendering_cost.md`` says why worst gaps, not fps.

    uv run python workbench/playground/audio-meters/meterprobe.py --url http://127.0.0.1:8125 \\
        --engine chromium --graph 10x256n_5x224e
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "workbench" / "playground" / "perf" / "pan-perf"))

from session import context_kwargs, session_cookie  # noqa: E402

PROBE = """
() => {
  const w = window
  w.__mp = { gaps: [], long: [], last: performance.now(), on: true }
  const tick = (t) => {
    const s = w.__mp
    s.gaps.push(t - s.last); s.last = t
    if (s.on) requestAnimationFrame(tick)
  }
  requestAnimationFrame(tick)
  try {
    new PerformanceObserver((list) => {
      for (const e of list.getEntries()) w.__mp.long.push(e.duration)
    }).observe({ type: 'longtask', buffered: false })
  } catch (e) {}
}
"""

COLLECT = """
() => {
  const s = window.__mp; s.on = false
  const gaps = s.gaps.slice(5).sort((a, b) => b - a)
  return { frames: s.gaps.length, worst: gaps.slice(0, 5), p99: gaps[Math.floor(gaps.length / 100)] || 0,
           long: s.long.length, longMax: Math.max(0, ...s.long), longSum: s.long.reduce((a, b) => a + b, 0) }
}
"""


def click_icon(page, name: str, within: str | None = None) -> None:
    """Click the button around the icon ``name``; with ``within``, the one in the row naming it."""
    clicked = page.evaluate(
        """([name, within]) => {
          for (const i of document.querySelectorAll('i')) {
            if (i.textContent.trim() !== name || !i.offsetParent) continue
            if (within) {
              const row = i.closest('.hw-list-item-hover')
              if (!row || !row.textContent.includes(within)) continue
            }
            (i.closest('button, .q-tab, .q-btn, [role=button]') || i).click()
            return true
          }
          return false
        }""",
        [name, within],
    )
    if not clicked:
        raise SystemExit(f"no icon {name!r}" + (f" in the row of {within!r}" if within else ""))


def open_graph(page, haystack: str, graph: str) -> None:
    """Load ``haystack`` in the haystack editor (this worktree's studio opens none), then ``graph``."""
    click_icon(page, "play_arrow")
    page.wait_for_timeout(1000)
    if not page.get_by_text(graph, exact=True).count():
        click_icon(page, "more_vert")
        page.get_by_text("Load…", exact=True).click()
        page.wait_for_timeout(1000)
        page.locator(".q-select__selected-value").last.click()  # the dialog's haystack menu
        page.locator(".q-menu .q-item").get_by_text(haystack, exact=True).click()
        page.get_by_role("button", name="Load", exact=True).click()
        page.wait_for_timeout(3000)
    page.get_by_text(graph, exact=True).first.click()


def measure(page, seconds: float, counters: dict) -> dict:
    counters["ws"] = 0
    counters["meter_bytes"] = 0
    page.evaluate(PROBE)
    start = time.monotonic()
    page.wait_for_timeout(seconds * 1000)
    elapsed = time.monotonic() - start
    result = page.evaluate(COLLECT)
    result["ws_per_s"] = round(counters["ws"] / elapsed, 2)
    result["meter_bytes_per_s"] = round(counters["meter_bytes"] / elapsed, 1)
    result["worst"] = [round(g, 1) for g in result["worst"]]
    result["p99"] = round(result["p99"], 1)
    result["longMax"] = round(result["longMax"], 1)
    result["longSum"] = round(result["longSum"], 1)
    return result


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--engine", default="chromium", choices=["chromium", "firefox"])
    ap.add_argument("--graph", default=None, help="open this graph, e.g. 10x256n_5x224e")
    ap.add_argument("--haystack", default="haystack", help="the haystack that lists --graph")
    ap.add_argument("--seconds", type=float, default=10.0)
    ap.add_argument("--settle", type=float, default=20.0, help="seconds after the graph opened")
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--no-listen", action="store_true", help="fold out, but do not open the input")
    ap.add_argument(
        "--synthetic",
        action="store_true",
        help="rewrite the frames' levels in the page to a moving signal, so the canvas draws (a silent mic)",
    )
    ap.add_argument("--shot", default=None, help="write a screenshot of the open fold-out here")
    args = ap.parse_args()

    counters = {"ws": 0, "meter_bytes": 0}
    with sync_playwright() as pw:
        engine = pw.firefox if args.engine == "firefox" else pw.chromium
        browser = engine.launch(headless=not args.headed)
        window = {"viewport": {"width": 1600, "height": 1000}}
        sized = context_kwargs(args.engine, "1600,1000") if args.headed else window
        context = browser.new_context(**sized)
        try:
            context.add_cookies([session_cookie()])
        except SystemExit:
            pass  # no users: a studio without auth, loopback only
        page = context.new_page()
        page.set_default_timeout(240_000)

        def on_ws(ws) -> None:
            ws.on("framereceived", lambda _payload: counters.__setitem__("ws", counters["ws"] + 1))

        page.on("websocket", on_ws)

        def on_response(response) -> None:
            if "/haybale-audio/meters/" not in response.url:
                return
            # The body never ends; count it from inside the page instead (below).

        page.on("response", on_response)
        page.goto(args.url, wait_until="domcontentloaded")
        page.wait_for_selector(".q-tabs, .q-tab, .q-btn", state="attached")
        page.wait_for_timeout(4000)
        if args.graph:
            open_graph(page, args.haystack, args.graph)
            page.wait_for_timeout(args.settle * 1000)

        # Count the meters route's bytes in the page: wrap fetch.
        page.evaluate(
            """() => {
              const orig = window.fetch
              window.__meterBytes = 0
              window.__synthetic = SYNTHETIC
              window.fetch = async (...a) => {
                const r = await orig(...a)
                if (String(a[0]).includes('/haybale-audio/meters/') && r.body) {
                  const [x, y] = r.body.tee()
                  const rd = y.getReader()
                  ;(async () => { for (;;) { const { value, done } = await rd.read(); if (done) break
                    window.__meterBytes += value.length } })()
                  if (!window.__synthetic) return new Response(x, { status: r.status, headers: r.headers })
                  // Rewrite each frame's levels to a moving, speech-like signal, so the canvas draws.
                  let pending = new Uint8Array(0)
                  let t = 0
                  const synth = new TransformStream({
                    transform(chunk, out) {
                      const all = new Uint8Array(pending.length + chunk.length)
                      all.set(pending); all.set(chunk, pending.length)
                      let at = 0
                      while (all.length - at >= 2) {
                        const len = all[at] | (all[at + 1] << 8)
                        if (all.length - at - 2 < len) break
                        const frame = all.slice(at, at + 2 + len)
                        let i = 2
                        while (i + 2 <= frame.length) {
                          const n = frame[i + 1]
                          for (let c = 0; c < n; c++) {
                            const env = 0.5 + 0.5 * Math.sin(t / 7 + c)
                            frame[i + 2 + c] = Math.min(255, Math.round(80 + 175 * env * Math.random()))
                          }
                          i += 2 + n
                        }
                        t++
                        out.enqueue(frame)
                        at += 2 + len
                      }
                      pending = all.slice(at)
                    }
                  })
                  return new Response(x.pipeThrough(synth), { status: r.status, headers: r.headers })
                }
                return r
              }
            }""".replace("SYNTHETIC", "true" if args.synthetic else "false")
        )

        # Open Audio Devices: its icon in the action slot.
        click_icon(page, "speaker")
        page.wait_for_timeout(1500)
        row = page.locator("text=System default").first
        row.wait_for(state="visible")

        closed = measure(page, args.seconds, counters)

        click_icon(page, "chevron_right", within="System default")
        page.wait_for_timeout(1000)
        if not args.no_listen:
            listen = page.get_by_role("button", name="Listen", exact=True)
            listen.wait_for(state="visible", timeout=20_000)
            listen.click()
            # Listening redraws the rows: wait for it, so its re-render is not measured.
            page.get_by_role("button", name="Stop listening", exact=True).wait_for(timeout=30_000)
            page.wait_for_timeout(3000)
        page.evaluate("() => { window.__meterBytes = 0 }")
        opened = measure(page, args.seconds, counters)
        meter_bytes = page.evaluate("() => window.__meterBytes")
        opened["meter_bytes_per_s"] = round(meter_bytes / args.seconds, 1)
        if args.shot:
            page.screenshot(path=args.shot)
        numbers = page.locator("text=/kHz/").all_inner_texts()

        # Fold in again, so the input closes.
        click_icon(page, "expand_more", within="System default")
        page.wait_for_timeout(1500)
        after = page.evaluate("() => window.__meterBytes")
        page.wait_for_timeout(2500)
        after2 = page.evaluate("() => window.__meterBytes")
        browser.close()

    print(  # noqa: T201  # the probe's report
        json.dumps(
            {
                "engine": args.engine,
                "graph": args.graph,
                "closed": closed,
                "open": opened,
                "numbers": numbers,
                "stream_stopped_after_fold_in": after2 == after,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
