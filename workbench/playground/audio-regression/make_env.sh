#!/usr/bin/env bash
# Make (or update) the soak's environment for one Python version: the umbrella's lock, with this
# checkout's packages over the umbrella's copies, as the worktree's studio has them
# (haywire-studio). Every library of every repository is there: haybale-speech for the STT axis.
#
#   workbench/playground/audio-soak/make_env.sh 3.12     # -> .haywire/soak-env-3.12
#   workbench/playground/audio-soak/make_env.sh 3.13
#
# Needs the umbrella checkout (HAYWIRE_UMBRELLA, default: the folder above haywire-repo).
set -euo pipefail

version="${1:?usage: make_env.sh <python version>}"
root="$(git rev-parse --show-toplevel)"
umbrella="${HAYWIRE_UMBRELLA:-$(cd -P "$(git -C "$root" rev-parse --path-format=absolute --git-common-dir)/../.." && pwd)}"
env_dir="$root/.haywire/soak-env-$version"

mkdir -p "$root/.haywire"
[ -e "$root/.haywire/.gitignore" ] || printf '*\n' > "$root/.haywire/.gitignore"
# Extra arguments go to uv sync: Python 3.13 has no python-rtmidi wheel and it does not build here,
# so: make_env.sh 3.13 --no-install-package python-rtmidi
UV_PROJECT_ENVIRONMENT="$env_dir" uv sync --project "$umbrella" --python "$version" --quiet "${@:2}"
overlay=()
for pkg in "$root"/packages/*/ "$root"/barn/*/; do
  [ -f "$pkg/pyproject.toml" ] && overlay+=(-e "${pkg%/}")
done
uv pip install --python "$env_dir/bin/python" --quiet "${overlay[@]}"
# haybale-speech as its default branch has it (the umbrella's checkout may be behind): exported with
# git archive into a folder per commit, so the umbrella's own checkout is not touched. SPEECH_REF
# picks another ref.
speech_repo="$umbrella/haybale-speech"
if [ -d "$speech_repo/.git" ]; then
  git -C "$speech_repo" fetch --quiet origin || true
  sha="$(git -C "$speech_repo" rev-parse --short "${SPEECH_REF:-origin/master}")"
  export_dir="$root/.haywire/haybale-speech-$sha"
  if [ ! -d "$export_dir" ]; then
    mkdir -p "$export_dir"
    git -C "$speech_repo" archive "$sha" | tar -x -C "$export_dir"
  fi
  uv pip install --python "$env_dir/bin/python" --quiet --no-deps --reinstall-package haybale-speech "$export_dir/barn/haybale-speech"
  echo "haybale-speech $sha installed"
fi
"$env_dir/bin/python" -V
echo "$env_dir/bin/python"
