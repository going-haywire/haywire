#!/usr/bin/env bash
# The spike's follow-up runs (see the design plan): one JSON line per run into $OUT.
set -uo pipefail
P312=${P312:?the 3.12 python with haywire-audiocore}; P314T=${P314T:?the 3.14t python}
OUT=${OUT:?the jsonl to append to}; TMP=$(mktemp -d)
HERE=$(cd "$(dirname "$0")" && pwd)
run() { local tag=$1 py=$2; shift 2; timeout -k 10 200 "$py" "$HERE/spike.py" --capture "BlackHole 16ch" --out "$TMP/r.json" "$@" >/dev/null 2>"$TMP/err" \
  && python3 -c "import json,sys;r=json.load(open('$TMP/r.json'));r['tag']='$tag';print(json.dumps(r))" >> "$OUT" \
  || echo "{\"tag\": \"$tag\", \"error\": true}" >> "$OUT"; tail -1 "$OUT" | cut -c1-160; }
# A: the blocking stream below the sweep's start, for long holds (3.12)
for h in 80 150; do for b in 30 40 50; do run "A-blocking-h$h" $P312 --design blocking --buffer-ms $b --hold-ms $h --seconds 40; done; done
# B: without a GIL, holds of another thread do not delay the producer (3.14t, C ring from low)
for h in 30 80 150; do for b in 20 30; do run "B-ft-h$h" $P314T --design cring --buffer-ms $b --hold-ms $h --seconds 40; done; done
# C: the floor with no load, twice each (both Pythons)
for py in 312 314T; do P=$([ $py = 312 ] && echo $P312 || echo $P314T); for b in 20 30 40 50; do for i in 1 2; do run "C-floor-$py" $P --design cring --buffer-ms $b --seconds 40; done; done; done
# D: a large ring keeps the backlog after a dropout: latency raises itself to the hold (3.12)
for h in 30 80 150; do run "D-ceiling-h$h" $P312 --design cring --buffer-ms 10 --ceiling-ms 500 --hold-ms $h --seconds 60; done
# E: under 4 busy threads (3.12), fewer GIL hand-offs per block
for args in "" "--lean" "--lean --chunk 4" "--lean --chunk 8"; do for b in 60 150; do run "E-busy" $P312 --design cring --buffer-ms $b --busy 4 --ceiling-ms 400 --seconds 30 $args; done; done
