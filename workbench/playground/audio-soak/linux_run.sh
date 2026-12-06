#!/usr/bin/env bash
# The audio soak's Linux baseline (haywire#323, slice 0): JACK on PipeWire, unattended.
#
#   workbench/playground/audio-soak/linux_run.sh            # everything, about 1 h 40 min
#   workbench/playground/audio-soak/linux_run.sh --quick    # the same, 10 s runs: to try it out
#
# What it does, in order:
#   1. checks what it needs (below), and stops with a list of what is missing; it installs nothing;
#   2. makes the soak's Python 3.12 environment in this checkout (.haywire/soak-env-3.12, by uv);
#   3. adds a virtual sound device, "soak-loop", for the run (see below);
#   4. a 30 s check that clicks played into the device come back through a graph;
#   5. the GIL sweep (13 runs of 1 min) and one hour at rest, through JACK on PipeWire;
#   6. copies the results into workbench/playground/audio-soak/results/linux-<date>/ and prints the
#      git commands that commit and push them.
#
# What it changes on this computer, and how it undoes it:
#   - It adds one PipeWire device while it runs: a virtual source named "soak-loop" (4 channels),
#     through PipeWire's Pulse layer (`pactl load-module module-null-sink ...`). It is a runtime
#     module: it is not written into any configuration file and is gone after a reboot anyway. The
#     script unloads it when it ends, also on Ctrl-C or an error (a trap). While it is there, the
#     desktop's sound settings list it as a microphone. If the script was killed hard (kill -9, power
#     off), the next run unloads the old one first; by hand: `pactl unload-module <id>` with the id
#     `pactl list short modules | grep soak_loop` shows.
#   - Nothing else: no file in ~/.config, /etc or /usr is written; PipeWire's quantum, sample rate
#     and JACK settings are read, never changed; no package is installed.
#   - Haywire itself, as in the studio, keeps a PipeWire configuration folder of its own for its
#     own processes in ~/.haywire/db/haybale_audio/pipewire/ (links to PipeWire's files, plus one
#     setting that stops PipeWire cancelling a Python callback's thread). PipeWire's own
#     configuration stays as it is, and no other program reads that folder.
#   - Files it writes: .haywire/soak-env-3.12 (the environment) and the results under
#     workbench/playground/audio-soak/results/, both in this checkout; uv may download Python 3.12
#     into its own folder (~/.local/share/uv) the first time.
#
# What it needs: Linux with PipeWire, its Pulse layer (pactl answers "PulseAudio (on PipeWire ...)")
# and its JACK layer (libjack from pipewire-jack); PortAudio (libportaudio2); git, uv, python3; the
# umbrella checkout around this one, as the studio has it (make_env.sh). Keep the computer awake and
# play no sound into "soak-loop" while it runs; other programs may play and record as usual.
set -euo pipefail

quick=0
[ "${1:-}" = "--quick" ] && quick=1

root="$(git rev-parse --show-toplevel)"
cd "$root"
here="workbench/playground/audio-soak"
results="$here/results"
stamp="$(date +%F)"
[ "$quick" = 1 ] && stamp="$stamp-quick"
out="$results/linux-$stamp"
device="soak-loop"
sink="soak_loop"
python_version="3.12"
tag="linux-$python_version"
[ "$quick" = 1 ] && tag="quick-$tag"
minutes=1
hour_minutes=60
smoke_minutes=0.5
if [ "$quick" = 1 ]; then
  minutes=0.17
  hour_minutes=0.5
  smoke_minutes=0.25
fi

mkdir -p "$out"
exec > >(tee -a "$out/run.log") 2>&1
say() { printf '\n== %s  %s\n' "$(date +%T)" "$*"; }
fail() {
  printf '\nSTOPPED: %s\n' "$*"
  exit 1
}

# --------------------------------------------------------------------------------------- 1. checks
say "1. What the run needs"
missing=()
[ "$(uname -s)" = Linux ] || fail "this is $(uname -s); the script is for Linux"
for cmd in git python3 gzip timeout; do
  command -v "$cmd" > /dev/null || missing+=("$cmd")
done
if command -v pactl > /dev/null; then
  server="$(pactl info 2> /dev/null | sed -n 's/^Server Name: //p')"
  case "$server" in
    *PipeWire*) echo "Pulse layer: $server" ;;
    *) missing+=("PipeWire's Pulse layer (pactl answers: '${server:-nothing}'): package pipewire-pulse") ;;
  esac
else
  missing+=("pactl: package pulseaudio-utils")
fi
command -v uv > /dev/null || missing+=("uv: https://docs.astral.sh/uv/ (installs in your home folder)")
umbrella="${HAYWIRE_UMBRELLA:-$(cd -P "$(git rev-parse --path-format=absolute --git-common-dir)/../.." && pwd)}"
[ -f "$umbrella/pyproject.toml" ] || missing+=("the umbrella checkout at $umbrella (or set HAYWIRE_UMBRELLA)")
branch="$(git branch --show-current)"
[ "$branch" = test/audio-soak-linux ] || missing+=("this checkout on the branch test/audio-soak-linux (it is on '$branch'): git fetch origin && git switch test/audio-soak-linux && git pull --ff-only")
if [ "${#missing[@]}" -gt 0 ]; then
  printf 'Missing:\n'
  printf '  - %s\n' "${missing[@]}"
  fail "install or fix the above, then run the script again"
fi
echo "branch $branch at $(git rev-parse --short HEAD), umbrella $umbrella"

# ---------------------------------------------------------------------------------- 2. environment
say "2. The soak's Python $python_version environment (.haywire/soak-env-$python_version)"
"$here/make_env.sh" "$python_version"
py="$root/.haywire/soak-env-$python_version/bin/python"

# Python reaches PortAudio and JACK: directly, or through PipeWire's pw-jack wrapper, which points
# the program at pipewire-jack's libjack when the system's libjack is another one.
check="$here/linux_check.py"
run=()
if ! why="$("$py" "$check" libs 2>&1)"; then
  echo "directly: $why"
  if command -v pw-jack > /dev/null && pw-jack "$py" "$check" libs > /dev/null 2>&1; then
    run=(pw-jack)
    echo "through pw-jack: JACK answers"
  else
    printf 'Missing:\n'
    case "$why" in
      *PortAudio*) echo "  - PortAudio: package libportaudio2 (Debian, Ubuntu) or portaudio (Fedora, Arch)" ;;
      *) echo "  - PipeWire's JACK layer: package pipewire-jack (Debian 12+, Ubuntu 24.04+; Fedora: pipewire-jack-audio-connection-kit; Ubuntu 22.04: pipewire-audio-client-libraries), or pw-jack on the PATH" ;;
    esac
    fail "$why"
  fi
fi

# ------------------------------------------------------------------------------- 3. the device
cleanup() {
  status=$?
  if [ -n "${module:-}" ]; then
    if pactl unload-module "$module" 2> /dev/null; then
      echo "removed the virtual device '$device' (module $module)"
    else
      echo "could not unload module $module: run 'pactl unload-module $module'"
    fi
  fi
  exit "$status"
}
trap cleanup EXIT
trap 'echo "interrupted"; exit 130' INT TERM

say "3. The virtual device '$device', for this run only"
for old in $(pactl list short modules | awk -v s="sink_name=$sink" '$0 ~ s {print $1}'); do
  echo "a device from an earlier run is still there: unloading module $old"
  pactl unload-module "$old" || true
done
module="$(pactl load-module module-null-sink media.class=Audio/Source/Virtual "sink_name=$sink" \
  channel_map=front-left,front-right,rear-left,rear-right "sink_properties=device.description=$device")" ||
  fail "PipeWire's Pulse layer did not add the virtual device (pactl load-module module-null-sink)"
echo "loaded: module $module (unloaded when the script ends)"
sleep 2

# The device's JACK name (PipeWire names a JACK client after the node's description), the server's
# sample rate and period, as JACK reports them.
info="$("${run[@]}" "$py" "$check" device "$device")" || fail "JACK lists no device named like '$device' with 4 channels both ways: $info"
echo "$info" > "$out/jack.json"
echo "JACK: $info"
jack_name="$("$py" -c 'import json, sys; print(json.load(sys.stdin)["device"])' <<< "$info")"
[ "$jack_name" = "$device" ] || echo "the device is called '$jack_name' in JACK"

{
  echo "date: $(date -Is)"
  echo "uname: $(uname -a)"
  echo "commit: $(git rev-parse HEAD)"
  echo "pipewire: $(pipewire --version 2> /dev/null | tail -1)"
  echo "pactl info:"
  pactl info | sed 's/^/  /'
  echo "settings metadata (read only):"
  (pw-metadata -n settings 2> /dev/null || echo "  pw-metadata not there") | sed 's/^/  /'
  echo "cpu: $(grep -m1 'model name' /proc/cpuinfo | cut -d: -f2-), $(nproc) cores"
  echo "memory: $(grep MemTotal /proc/meminfo)"
  echo "run through: ${run[*]:-directly}"
} > "$out/environment.txt"

# Device In records the device's channel 4, Device Out plays on channels 1-2; the loopback plays a
# click on channel 4 and finds it again on channel 1. Device Buffer 20 ms, as on macOS.
flags=(--in-device "$jack_name" --in-channels 4-4 --out-device "$jack_name" --loop-device "$jack_name"
  --ref-ch 3 --cap-ch 0 --loop-backend jack --buffer-ms 20 --latency)

# ---------------------------------------------------------------------------------- 4. smoke test
say "4. Clicks through the graph ($smoke_minutes min)"
rm -f "$results/smoke-$tag.summary.json" "$results/dur-$tag.summary.json" # an earlier run's
"${run[@]}" "$py" "$here/soak.py" --name "smoke-$tag" --minutes "$smoke_minutes" --warmup 3 "${flags[@]}" \
  > "$results/smoke-$tag.log" 2>&1 || true
[ -f "$results/smoke-$tag.summary.json" ] || fail "the check run wrote no summary: see $results/smoke-$tag.log"
"$py" "$check" smoke "$results/smoke-$tag.summary.json" || fail "the check run failed (log: $results/smoke-$tag.log)"

# ----------------------------------------------------------------------------------- 5. the runs
say "5a. The GIL sweep: 13 runs of $minutes min"
"${run[@]}" "$py" "$here/sweep.py" gil --minutes "$minutes" --tag "$tag" "${flags[@]}" || echo "the sweep ended with an error; going on"

say "5b. One hour at rest ($hour_minutes min)"
timeout --signal=INT --kill-after=60 "$(((${hour_minutes%.*} + 15) * 60))" \
  "${run[@]}" "$py" "$here/soak.py" --name "dur-$tag" --minutes "$hour_minutes" --warmup 3 --prefill 8 "${flags[@]}" \
  > "$results/dur-$tag.log" 2>&1 || echo "the hour run ended with an error: see dur-$tag.log; going on"
"$py" "$here/report.py" "dur-$tag" > "$out/dur-$tag.report.json" 2>&1 || true

# --------------------------------------------------------------------------------- 6. the results
say "6. Results into $out"
shopt -s nullglob
for f in "$results/gil-$tag.md" "$results/gil-$tag.csv" "$results/gil-$tag"-*.summary.json "$results/gil-$tag"-*.log \
  "$results/smoke-$tag".{summary.json,log} "$results/dur-$tag".{summary.json,log}; do
  if [ -f "$f" ]; then cp "$f" "$out/"; fi
done
for f in "$results/gil-$tag"-*.jsonl "$results/smoke-$tag"{,.loopback}.jsonl "$results/dur-$tag"{,.loopback}.jsonl; do
  if [ -f "$f" ]; then gzip -c "$f" > "$out/$(basename "$f").gz"; fi
done
du -sh "$out"
if [ -f "$out/gil-$tag.md" ]; then cat "$out/gil-$tag.md"; fi

cat << EOF

Done. The virtual device is removed as the script ends. To send the results, run these three lines
in $root:

  git add -f $out
  git commit -m "test(audio): the soak's Linux baseline, JACK on PipeWire (#323 slice 0)"
  git push origin test/audio-soak-linux

EOF
