#!/usr/bin/env bash
# usage: equal.sh <label> <sha> [p] — A or D at the settings that give E's real buffers
set -uo pipefail
label=$1; sha=$2; pyc=${3:-}
W=${HAYWIRE_WORKTREE:?set HAYWIRE_WORKTREE}
S=$(cd "$(dirname "$0")" && pwd)
cd "$W"
git checkout -q --detach "$sha" || exit 1
"$S/make_env.sh" 3.12 >/dev/null 2>&1 || { echo make_env failed; exit 1; }
PY=.haywire/soak-env-3.12/bin/python
run() { name=$1; shift; echo "== $name"; timeout -k 10 180 $PY "$S/tone_soak.py" --name "$name" --seconds 60 --out-dir "$S/results" "$@" 2>"$S/results/$name.err" | tail -1; }
SPK=(--device "MacBook Pro Speakers" --amp 0.003)
for suffix in "" $pyc; do
  flag=""; [ "$suffix" = p ] && flag="--python-callbacks"
  for b in 60 100; do run "Q-$label-H30-spk$b$suffix" "${SPK[@]}" --buffer-ms $b --hold-ms 30 $flag; done
  for b in 300 450; do run "Q-$label-H80-spk$b$suffix" "${SPK[@]}" --buffer-ms $b --hold-ms 80 $flag; done
done
