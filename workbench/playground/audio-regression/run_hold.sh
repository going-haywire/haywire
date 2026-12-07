#!/usr/bin/env bash
# usage: run_commit.sh <label> <sha> [extra configs: p]
set -uo pipefail
label=$1; sha=$2; pyc=${3:-}
W=${HAYWIRE_WORKTREE:?set HAYWIRE_WORKTREE to the worktree whose checkout is switched}
S=$(cd "$(dirname "$0")" && pwd)
cd "$W"
git checkout -q --detach "$sha" || exit 1
workbench/playground/audio-soak/make_env.sh 3.12 >/dev/null 2>&1 || { echo make_env failed; exit 1; }
PY=.haywire/soak-env-3.12/bin/python
SECS=${SECS:-60}
run() { name=$1; shift; echo "== $name"; timeout -k 10 180 $PY "$S/tone_soak.py" --name "$name" --seconds $SECS --out-dir "$S/results" "$@" 2>"$S/results/$name.err" | tail -1; }
for suffix in "" $pyc; do
  flag=""; [ "$suffix" = p ] && flag="--python-callbacks"
  for b in ${BUFS:-100 40 20}; do
    run "$label-H$HOLD-spk$b$suffix" --hold-ms $HOLD --device "MacBook Pro Speakers" --amp 0.003 --buffer-ms $b $flag
    run "$label-H$HOLD-bh$b$suffix" --hold-ms $HOLD --device "BlackHole 16ch" --capture "BlackHole 16ch" --amp 0.5 --buffer-ms $b $flag
  done
done
