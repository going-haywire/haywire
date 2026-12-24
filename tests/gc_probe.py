"""TEMPORARY measurement probe for #620, removed before the PR is ready.

Per test: the collector's time, the frozen count, unfreezes, peak RSS.

Load with ``-p _gc_probe`` (its folder on PYTHONPATH). Each xdist worker writes one JSON line per
test to ``$GC_PROBE_DIR/<worker>.jsonl``; the controller prints a summary at the end.
"""

from __future__ import annotations

import gc
import json
import os
import resource
import statistics
import time
from pathlib import Path

import pytest

_DIR = Path(os.environ.get("GC_PROBE_DIR", "reports/gc_probe"))
_current: list[str | None] = [None]
_unfreezes: list[str | None] = []
_gc_time = [0.0, 0.0]  # all collections, full (gen 2) collections
_gc_start = [0.0]

_orig_unfreeze = gc.unfreeze
_orig_freeze = gc.freeze

_released: list[tuple[str | None, int]] = []
# The frozen count after the last freeze, 0 after an unfreeze: gc.get_freeze_count() walks the whole
# permanent generation, too slow to call for each test.
_frozen = [0]


def _unfreeze() -> None:
    _unfreezes.append(_current[0])
    _orig_unfreeze()
    _frozen[0] = 0
    # What the freeze kept: objects dropped while frozen that only a collection frees.
    _released.append((_current[0], gc.collect()))


def _freeze() -> None:
    _orig_freeze()
    _frozen[0] = gc.get_freeze_count()


gc.unfreeze = _unfreeze
gc.freeze = _freeze


def _cb(phase: str, info: dict) -> None:
    if phase == "start":
        _gc_start[0] = time.perf_counter()
    else:
        d = time.perf_counter() - _gc_start[0]
        _gc_time[0] += d
        if info.get("generation") == 2:
            _gc_time[1] += d


gc.callbacks.append(_cb)


def _worker(config: pytest.Config) -> str:
    wi = getattr(config, "workerinput", None)
    return wi["workerid"] if wi else "main"


_out: list = []


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_protocol(item: pytest.Item, nextitem):
    _current[0] = item.nodeid
    n_unfreeze = len(_unfreezes)
    frozen_before = _frozen[0]
    gc0, gc2 = _gc_time
    t = time.perf_counter()
    yield
    dur = time.perf_counter() - t
    try:
        from haywire.core.execution import gc_freeze

        running = gc_freeze.running_graphs()
    except Exception:
        running = -1
    if not _out:
        _DIR.mkdir(parents=True, exist_ok=True)
        _out.append(open(_DIR / f"{_worker(item.config)}.jsonl", "w"))
    fixtures = getattr(item, "fixturenames", ())
    rec = {
        "id": item.nodeid,
        "studio": "studio" in fixtures,
        "user": "user" in fixtures or "studio_user" in fixtures,
        "frozen_before": frozen_before,
        "frozen_after": _frozen[0],
        "unfreezes": len(_unfreezes) - n_unfreeze,
        "released": sum(n for _, n in _released[n_unfreeze:]),
        "running": running,
        "dur": dur,
        "gc": _gc_time[0] - gc0,
        "gc2": _gc_time[1] - gc2,
        "rss_kb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "t": time.time(),
    }
    _out[0].write(json.dumps(rec) + "\n")
    _out[0].flush()


def pytest_terminal_summary(terminalreporter, exitstatus, config):
    if getattr(config, "workerinput", None):
        return
    for line in summarize(_DIR):
        terminalreporter.write_line(line)


# --- report ---


def _mean(xs):
    return statistics.fmean(xs) if xs else float("nan")


def load(d: Path) -> dict[str, list[dict]]:
    return {
        p.stem: [json.loads(line) for line in p.read_text().splitlines() if line]
        for p in sorted(d.glob("*.jsonl"))
    }


def classify(recs: list[dict]) -> None:
    peak = max((r["frozen_before"] for r in recs), default=0)
    seen = False
    for r in recs:
        if peak > 100_000 and r["frozen_before"] >= peak * 0.5:
            r["state"] = "frozen"
            seen = True
        elif seen:
            r["state"] = "thawed"
        else:
            r["state"] = "pre"


def summarize(d: Path) -> list[str]:
    workers = load(d)
    out = ["", "=== gc probe (#620) ==="]
    allr = []
    for w, recs in workers.items():
        classify(recs)
        allr += recs
        n = len(recs)
        thawed = [r for r in recs if r["state"] == "thawed"]
        first_thaw = next((i for i, r in enumerate(recs) if r["state"] == "thawed"), None)
        unfreezers = [r["id"] for r in recs if r["unfreezes"]]
        out.append(
            f"{w}: tests {n}, peak RSS {max(r['rss_kb'] for r in recs) / 1024:.0f} MiB, "
            f"frozen peak {max(r['frozen_before'] for r in recs)}, "
            f"tests thawed {len(thawed)} (from #{first_thaw}), tests calling unfreeze {len(unfreezers)}, "
            f"freed after unfreezes {sum(r.get('released', 0) for r in recs)}, "
            f"wall {recs[-1]['t'] - recs[0]['t'] + recs[0]['dur']:.0f} s"
        )
        if unfreezers:
            out.append(f"   first unfreezer: {unfreezers[0]}")
    out.append(
        "sum of worker peak RSS: "
        f"{sum(max(r['rss_kb'] for r in v) for v in workers.values()) / 1024:.0f} MiB"
    )
    for label, sel in (("studio", lambda r: r["studio"]), ("other", lambda r: not r["studio"])):
        rs = [r for r in allr if sel(r)]
        out.append(
            f"{label}: n {len(rs)}, mean {_mean([r['dur'] for r in rs]):.3f} s, "
            f"gc {_mean([r['gc'] for r in rs]):.3f} s (full {_mean([r['gc2'] for r in rs]):.3f} s), "
            f"sum {sum(r['dur'] for r in rs):.0f} s"
        )
        for st in ("pre", "frozen", "thawed"):
            ss = [r for r in rs if r["state"] == st]
            if ss:
                out.append(
                    f"   {st}: n {len(ss)}, mean {_mean([r['dur'] for r in ss]):.3f} s, "
                    f"gc {_mean([r['gc'] for r in ss]):.3f} s"
                )
    out.append(f"total gc time {sum(r['gc'] for r in allr):.0f} s of {sum(r['dur'] for r in allr):.0f} s")
    return out
