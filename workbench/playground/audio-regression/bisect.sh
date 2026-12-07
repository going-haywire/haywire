#!/usr/bin/env bash
# usage: bisect.sh <label> <sha> — the configurations that tell E and A apart
set -uo pipefail
label=$1; sha=$2
W=${HAYWIRE_WORKTREE:?set HAYWIRE_WORKTREE}
S=$(cd "$(dirname "$0")" && pwd)
cd "$W"
git checkout -q --detach "$sha" || exit 1
"$S/make_env.sh" 3.12 >/dev/null 2>&1 || { echo make_env failed; exit 1; }
PY=.haywire/soak-env-3.12/bin/python
run() { name=$1; shift; echo "== $name"; timeout -k 10 180 $PY "$S/tone_soak.py" --name "$name" --seconds 60 --out-dir "$S/results" "$@" 2>"$S/results/$name.err" | tail -1; }
SPK=(--device "MacBook Pro Speakers" --amp 0.003); BH=(--device "BlackHole 16ch" --capture "BlackHole 16ch" --amp 0.5)
run "X-$label-spk20" "${SPK[@]}" --buffer-ms 20
run "X-$label-H30-spk20" "${SPK[@]}" --buffer-ms 20 --hold-ms 30
run "X-$label-H30-bh20" "${BH[@]}" --buffer-ms 20 --hold-ms 30
run "X-$label-H80-spk100" "${SPK[@]}" --buffer-ms 100 --hold-ms 80
run "X-$label-H80-bh100" "${BH[@]}" --buffer-ms 100 --hold-ms 80
