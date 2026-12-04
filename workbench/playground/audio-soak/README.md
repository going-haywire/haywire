# Audio soak harness (haywire#232, part 3)

Pushes live audio graphs along one axis at a time until audio fails, and records where the edge is
and what failed first. Made to be run again: after
[#323](https://github.com/going-haywire/haywire/issues/323) (the C callbacks), on Linux, on Windows.
The results of the first soak are in `workbench/plans/2026-12-04-audio-soak-results.md`.

| File | What |
|---|---|
| `make_env.sh` | An environment per Python version (`.haywire/soak-env-<v>`): the umbrella's lock with this checkout's packages over it, as the worktree's studio has them; haybale-speech included |
| `soak.py` | One run: builds a graph, runs it headless with the Interpreter, measures, writes `results/<name>.jsonl` (a line a second) and `.summary.json` |
| `probe.py` | The instruments (below); `probe.py --out f.jsonl` runs the loopback alone, beside a studio |
| `sweep.py` | One axis: a named plan of runs and a table of them, `results/<plan>.md` and `.csv`; `--retable` rebuilds a table from its results |
| `studio_soak.py` | The studio axis: browser tabs on a graph running in the studio, the meters, the studio's CPU and memory |
| `report.py` | A long run's series: memory slope, FIFO depth, drift integral and latency per ten minutes; `--plot` |
| `graphs/` | The graphs `soak.py --save` writes, for runs in the studio |

The repository keeps the plan tables (`results/<plan>.md`) and the summaries of runs that have no
table (the hour runs, the studio runs). Every other result stays local (`.gitignore`); add one the
report cites with `git add -f`.

## Running

```sh
workbench/playground/audio-soak/make_env.sh 3.12
workbench/playground/audio-soak/make_env.sh 3.13 --no-install-package python-rtmidi   # no 3.13 wheel
PY=.haywire/soak-env-3.12/bin/python

$PY workbench/playground/audio-soak/soak.py --name base --minutes 2 --latency           # one run
$PY workbench/playground/audio-soak/sweep.py --list                                    # the plans
$PY workbench/playground/audio-soak/sweep.py blocks --minutes 1 --tag 3.12             # an axis
$PY workbench/playground/audio-soak/report.py dur-3.12 --plot /tmp/dur.png             # a long run
```

`soak.py --help` lists every knob. The ones that are module constants or per-device settings in
haybale-audio are set in the soak's process only: `--line-block` (`lines.LINE_BLOCK`, frames per
input callback), `--chunk` (`lines.CHUNK_FRAMES`, frames per output write) and `--buffer-ms` (Device
Out's Device Buffer, otherwise read from `~/.haywire/audio-devices.toml`, which the soak never
writes).

## Devices

The soak needs no microphone, no speaker and no person. It plays and listens through a loopback
device: BlackHole on macOS (`brew install blackhole-16ch`); on Linux a PipeWire null sink or
`snd-aloop`; on Windows VB-Cable. By default:

- Device In records channel 16 of `BlackHole 16ch` (`--in-channels 16-16`);
- Device Out plays on `BlackHole 16ch`, a mono block on channels 1–2;
- the loopback plays a click on channel 16 every second and finds it again on channel 1
  (`--ref-ch 15 --cap-ch 0`, counted from 0).

Check that nothing else plays into the device first (`probe.py --mode silent --seconds 3 --out
/tmp/x.jsonl`, then read `peak_ref` and `peak_cap`). A run whose Device Out plays on real speakers
(the two-clock drift run) passes `--max-in-peak 0.0005`, which stops it if the input carries
anything audible.

## What is measured

| Measure | Where it comes from |
|---|---|
| `in_lost` | Device In's `lost`: blocks dropped because its queue (0.5 s) was full |
| `in_short_pct` | input the device never handed to Python: callbacks after 10 s, times their frames, against 48 kHz (`lost` and `overflow` miss it, #344) |
| `in_overflows` | Device In's `overflow`: PortAudio's `input_overflow`, the device lost input |
| `out_stalls` | Device Out's `stalls`: its queue ran dry (the flow late) |
| `out_late` | Device Out's `late`: the device ran dry while audio played (the program late) |
| `out_queue_ms`, `out_depth`, `drift_integral` | Device Out's PullBuffer: the drift FIFO and its PI controller |
| `cb_dur_us` | the PortAudio input callback's Python time (sounddevice's wrapper and `InputLine._on_audio`), p50/p99/max |
| `cb_gap_ms` | time between callback starts; a GIL wait shows as a long gap |
| `cb_lag_ms` | PortAudio's `currentTime - inputBufferAdcTime` at the callback's entry |
| `gil_wait_ms` | a thread that sleeps 1 ms, again and again: what it oversleeps |
| `latency_ms` | the loopback: from the device's input through Device In, the graph and Device Out to the device's output, sample-exact |
| `rss_mb`, `cpu_pct`, `threads` | the process (psutil) |
| speech `end_to_text_s` | the loopback plays haybale-speech's fixture; end of the utterance to Transcribe's text |

## Traps found while building it

- **Two PortAudio streams on one device in one process interfere** (Core Audio): a blocking duplex
  stream opened after the graph's Lines fails with `PaErrorCode -9986`, and opened before them,
  neither stream gets audio. So the loopback runs in a process of its own (`LoopbackProcess`).
- On BlackHole, a 300 ms Device Buffer makes the device take 4096 frames at once: the queue
  saw-tooths between 0 and 50 ms, and the drift controller's integral runs to its limit.
- Python 3.13: `python-rtmidi` (haybale-protokol-midi) has no wheel and does not build here;
  `make_env.sh 3.13 --no-install-package python-rtmidi`.

## Runs in the studio

`soak.py --save workbench/playground/audio-soak/graphs/<name>.haywire <flags>` writes the graph a
run would use. Then, in this order:

1. start the loopback (`probe.py --device "BlackHole 64ch" --ref 63 --cap 0 --seconds 1800 --out
   results/studio.loopback.jsonl`), before the graph opens the device;
2. start the worktree's studio (`python3 dev/scripts/studio.py start`), and open and start the graph
   (Farmhand's `haybale-haystack_open_graph` and `_start_graph`);
3. check that clicks come back (`latency_ms` in the loopback's lines). If Device In says *opened again
   to revive it* and no click returns, stop and start the graph (#343);
4. `uv run python workbench/playground/audio-soak/studio_soak.py --name studio-tabs4 --tabs 4
   --minutes 3 --no-loopback` (add `--meters` for the Audio Devices meters). Each tab shows the
   running graph, picked from the Haystack panel; the left bar's buttons are clicked by position at a
   1600 × 1000 viewport (`HAYSTACK_BUTTON`, `AUDIO_DEVICES_BUTTON`), since they carry no text to find
   them by;
5. read the nodes' counters on their status lines (Farmhand's `haybale-graph-editor_inspect_node`,
   `status`), and stop the graph, the loopback and the studio.
