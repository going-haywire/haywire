#!/usr/bin/env python3
"""For each design, load and Python: the lowest latency at which the tone plays clean (spike.py).

For each cell, the Device Buffer rises from just below the load's hold until a short run plays clean
(no gap in the captured tone, the design's own counter at 0), and a longer run confirms it. A
design whose queue creeps (latency far beyond what was queued) fails the cell at once.

    python3 sweep.py --python 3.12=.haywire/soak-env-3.12/bin/python \\
        --python 3.14t=/path/to/ft314/bin/python --out results/sweep.jsonl
"""

# ruff: noqa: T201
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
BUFFERS = [10, 15, 20, 30, 40, 50, 60, 80, 100, 130, 160, 200, 260, 330, 400]
LOADS: list[tuple[str, list[str], float]] = [
    ("none", [], 0),
    ("hold 10 ms", ["--hold-ms", "10"], 10),
    ("hold 30 ms", ["--hold-ms", "30"], 30),
    ("hold 80 ms", ["--hold-ms", "80"], 80),
    ("hold 150 ms", ["--hold-ms", "150"], 150),
    ("4 busy threads", ["--busy", "4"], 0),
]
DESIGNS = ["cring", "blocking", "pycb"]


def one(
    py: str, design: str, buffer_ms: float, load: list[str], seconds: float, out: Path
) -> dict[str, Any]:
    cmd = [py, str(HERE / "spike.py"), "--design", design, "--buffer-ms", str(buffer_ms)]
    cmd += load + ["--capture", "BlackHole 16ch", "--seconds", str(seconds), "--out", str(out)]
    try:
        subprocess.run(cmd, check=True, timeout=seconds + 60, capture_output=True)
        return json.loads(out.read_text())
    except (subprocess.SubprocessError, OSError, json.JSONDecodeError) as exc:
        return {"error": str(exc)[:200]}


def clean(r: dict[str, Any]) -> bool:
    return "error" not in r and r.get("tone") and r.get("gaps") == 0 and r.get("dry") == 0


def creeps(r: dict[str, Any]) -> bool:
    lat = r.get("loop_latency_max_ms")
    return lat is not None and lat > 2 * float(r["buffer_ms"]) + 300


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--python", action="append", required=True, help="label=path")
    p.add_argument("--designs", default=",".join(DESIGNS))
    p.add_argument("--loads", default=",".join(name for name, _, _ in LOADS))
    p.add_argument("--search-seconds", type=float, default=15)
    p.add_argument("--confirm-seconds", type=float, default=40)
    p.add_argument("--out", required=True)
    args = p.parse_args()
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".run.json")
    pythons = [tuple(x.split("=", 1)) for x in args.python]
    wanted = set(args.loads.split(","))
    for label, py in pythons:
        for design in args.designs.split(","):
            for name, load, hold in LOADS:
                if name not in wanted:
                    continue
                cell: dict[str, Any] = {"python": label, "design": design, "load": name, "tries": []}
                start = max([b for b in BUFFERS if b <= hold * 0.8] or [BUFFERS[0]])
                for b in [b for b in BUFFERS if b >= start]:
                    r = one(py, design, b, load, args.search_seconds, tmp)
                    cell["tries"].append(r)
                    print(
                        label,
                        design,
                        name,
                        b,
                        {k: r.get(k) for k in ("gaps", "dry", "loop_latency_ms")},
                        flush=True,
                    )
                    if creeps(r):
                        cell["result"] = {"failed": "the queue creeps", "at_buffer_ms": b, **r}
                        break
                    if clean(r):
                        c = one(py, design, b, load, args.confirm_seconds, tmp)
                        cell["tries"].append(c)
                        if clean(c):
                            cell["result"] = c
                            break
                else:
                    cell["result"] = {"failed": f"not clean up to {BUFFERS[-1]} ms"}
                with out.open("a") as f:
                    f.write(json.dumps(cell) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
