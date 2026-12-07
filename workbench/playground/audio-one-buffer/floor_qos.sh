#!/usr/bin/env bash
# The floor with no load: the producer thread at default and at interactive QoS (macOS), C ring.
set -uo pipefail
PY=${PY:?python with haywire-audiocore}; OUT=${OUT:?jsonl}; TMP=$(mktemp -d); HERE=$(cd "$(dirname "$0")" && pwd)
for qos in "" "--qos"; do for b in 15 20 30; do for i in 1 2 3; do
  timeout -k 10 200 "$PY" "$HERE/spike.py" --design cring --buffer-ms $b --capture "BlackHole 16ch" --seconds 40 --out "$TMP/r.json" $qos >/dev/null 2>&1 \
    && cat "$TMP/r.json" | python3 -c "import json,sys;print(json.dumps(json.load(sys.stdin)))" >> "$OUT"
done; done; done
