#!/usr/bin/env python3
"""Checks ``linux_run.sh`` makes, in the soak's environment: one per command, exit 0 when it holds.

linux_check.py libs                  # PortAudio loads and a JACK server answers
linux_check.py device <part>         # the JACK device whose name holds <part>: JSON on stdout
linux_check.py smoke <summary.json>  # the check run went through JACK and its clicks came back
"""

# A command-line tool: it reports on stdout.
# ruff: noqa: T201

from __future__ import annotations

import json
import sys
from typing import Any


def libs() -> int:
    try:
        import sounddevice  # noqa: F401  # haybale-audio needs PortAudio even on the JACK path
    except OSError as exc:
        print(f"PortAudio: {exc}")
        return 1
    from haybale_audio.io import jack_system

    if not jack_system.server_answers():
        print("JACK: no JACK server answers (no libjack, or not PipeWire's)")
        return 1
    return 0


def device(part: str) -> int:
    from haybale_audio.io import jack_system

    client = jack_system.connect("Haywire soak check")
    if client is None:
        print(json.dumps({"device": None, "error": "no JACK server answers"}))
        return 1
    try:
        ports = client.get_ports(is_audio=True)
        reads, _ = jack_system._grouped("input", ports)  # ports Device In reads
        writes, _ = jack_system._grouped("output", ports)  # ports Device Out writes
        names = [n for n in reads if n in writes and part.lower() in n.lower()]
        info: dict[str, Any] = {
            "device": names[0] if names else None,
            "rate": int(client.samplerate),
            "period": int(client.blocksize),
            "reads": {n: reads[n] for n in names},
            "writes": {n: writes[n] for n in names},
            "all_inputs": sorted(reads),
            "all_outputs": sorted(writes),
        }
    finally:
        client.close()
    print(json.dumps(info))
    if not names:
        return 1
    if len(info["reads"][names[0]]) < 4 or len(info["writes"][names[0]]) < 4:
        print(f"'{names[0]}' has fewer than 4 channels a direction", file=sys.stderr)
        return 1
    return 0


def smoke(path: str) -> int:
    with open(path) as f:
        s = json.load(f)
    cb, lb = s.get("callback", {}), s.get("loopback", {}) or {}
    problems = []
    if "jack" not in cb.get("paths", []):
        problems.append(f"the input ran through {cb.get('paths')}, not JACK")
    if not cb.get("calls"):
        problems.append("no input callback ran")
    if not cb.get("line_frames_per_s"):
        problems.append("no frames reached the Input Line")
    if lb.get("error"):
        problems.append(f"loopback: {lb['error']}")
    if not lb.get("clicks_back"):
        problems.append(
            f"no click came back ({lb.get('clicks_sent')} sent; the device's input peak "
            f"{lb.get('peak_ref')}, the graph's output peak {lb.get('peak_cap')})"
        )
    print(
        json.dumps(
            {
                "paths": cb.get("paths"),
                "calls": cb.get("calls"),
                "line_frames_per_s": cb.get("line_frames_per_s"),
                "line_rate": cb.get("line_rate"),
                "clicks": f"{lb.get('clicks_back')}/{lb.get('clicks_sent')}",
                "latency_ms": lb.get("latency_ms"),
                "after_warmup": s.get("after_warmup"),
            }
        )
    )
    for problem in problems:
        print(f"  - {problem}")
    return 1 if problems else 0


def main(argv: list[str]) -> int:
    match argv:
        case ["libs"]:
            return libs()
        case ["device", part]:
            return device(part)
        case ["smoke", path]:
            return smoke(path)
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
