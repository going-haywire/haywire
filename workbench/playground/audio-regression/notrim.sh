#!/usr/bin/env bash
# usage: trim.sh <label> <sha> [p] — a large Device Buffer under 80 ms holds, speakers and BlackHole
set -uo pipefail
label=$1; sha=$2; pyc=${3:-}
W=${HAYWIRE_WORKTREE:?set HAYWIRE_WORKTREE}
S=$(cd "$(dirname "$0")" && pwd)
cd "$W"
git checkout -q --detach "$sha" || exit 1
"$S/make_env.sh" 3.12 >/dev/null 2>&1 || { echo make_env failed; exit 1; }
PY=.haywire/soak-env-3.12/bin/python
run() { name=$1; shift; echo "== $name"; timeout -k 10 180 $PY "$S/tone_soak.py" --name "$name" --seconds 60 --out-dir "$S/results" "$@" 2>"$S/results/$name.err" | tail -1; }
for suffix in "" $pyc; do
  flag=""; [ "$suffix" = p ] && flag="--python-callbacks"
  run "N-$label-H80-spk450$suffix" --device "MacBook Pro Speakers" --amp 0.003 --buffer-ms 450 --hold-ms 80 --no-trim $flag
  run "N-$label-H80-bh450$suffix" --device "BlackHole 16ch" --capture "BlackHole 16ch" --amp 0.5 --buffer-ms 450 --hold-ms 80 --no-trim $flag
done
