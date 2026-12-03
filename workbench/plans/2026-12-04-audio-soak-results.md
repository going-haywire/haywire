# Audio soak: live audio pushed to its limits (haywire#232, part 3)

Date: 2026-12-03/04 · Branch: `test/audio-soak` · Issue: [#232](https://github.com/going-haywire/haywire/issues/232) (part 3) · For: [#323](https://github.com/going-haywire/haywire/issues/323) · Harness: [workbench/playground/audio-soak/](../playground/audio-soak/README.md)

| Status | measured on macOS (Core Audio through PortAudio), Python 3.12 and 3.13; studio, streams and the 3.13 sweeps blocked (below) |
|---|---|

## Summary

- **At rest the Python callbacks hold.** Four hour-long runs on Python 3.12 and 3.13 lost no block: 0 lost, 0 overflow, 0 stalls, and no drift overflow. Memory stayed flat (0.02 MB/h). The input callback takes 60–70 µs at p50 and 280–430 µs at p99. Latency held at 156 ms ± 10 ms with the owner's 20 ms Device Buffer. The only events were 1–16 `late` an hour, at moments when other soak processes started.
- **Under GIL load, input is lost silently.** Any thread of the process that holds the GIL stalls PortAudio's input callback, and Core Audio drops the cycles it missed without flagging them. The share of input lost tracks the time the GIL is held: 2 % at 20 ms holds, 10 % at 100 ms, 28 % with full collections of 10 M objects, and **71 % with 8 busy Python threads**. Device In's `overflow` and `lost` stay at 0 throughout ([#344](https://github.com/going-haywire/haywire/issues/344)). At a 20 ms Device Buffer the output drops out from 20 ms holds on (`late`). Importing torch held the GIL for 5.4 s at once and caused a false *silent* revive.
- **Latency is mostly PortAudio's blocking ring, not Haywire.** A Device Buffer of 20 ms gives 63–105 ms on Core Audio, and 300 ms (the default for a device not added) gives 0.77 s ([#342](https://github.com/going-haywire/haywire/issues/342)). End to end through a graph: 763 ms at the defaults, 156 ms at a 20 ms buffer, and **35.5 ms at best clean** (blocks of 64, Prefill 4, Device Buffer 5 ms). A raw PortAudio passthrough measures 26.7 ms.
- **One device for both directions loses its input** at every start for about 3 s, and in 5 of about 45 starts for good ([#343](https://github.com/going-haywire/haywire/issues/343)). That covers a USB headset or an audio interface on macOS.
- **The graph is not the limit.** 200 hops, 32 subscribers, 4 Device Outs and 16k-tap FIRs ran clean. A pure-Python node fails exactly at the block period (6 ms on a 5.33 ms block). Churn (120 start/stop cycles, 966 live edits) and speech to text in the same process ran clean.
- **#323: worth it, for input integrity rather than for latency.** See *Recommendation on #323*.

## Machine and method

MacBook Pro M1 Max, 64 GB, macOS 27.2.1, PortAudio V19.7.0-devel (sounddevice 0.5), Python 3.12.0 and 3.13.17, haywire at `5ed952e49` plus the harness. haybale-speech at `24e5004` (its `origin/master`; the umbrella's checkout is five merges behind), Whisper small.

The graphs run headless with the Interpreter, in a process of their own (`soak.py`). Default graph: Begin Play → Device In ← Audio Event → Device Out, with Device In recording channel 16 of BlackHole 16ch and Device Out playing on channels 1–2. A loopback process plays a click on channel 16 every second and finds it again on channel 1, sample-exact, for the end-to-end latency (input through Device In, the graph and Device Out to the output). Every second the harness records:

- the PortAudio input callback's time, the gap between calls and PortAudio's lag;
- a 1 ms sleeper's oversleep (the GIL's wait);
- Device In's and Device Out's counters, and the drift FIFO and its integral;
- CPU and RSS.

Input loss is the callbacks that arrived against the device's clock, after warm-up. Details and traps are in the [harness README](../playground/audio-soak/README.md). Runs are 1 minute unless the table says otherwise. Results: `workbench/playground/audio-soak/results/*.md` (tables), `*.summary.json`.

Some runs overlapped: the hour runs ran beside the sweeps, on other devices.

## Limits per axis

| Axis | Safe | The edge | What broke first |
|---|---|---|---|
| Duration | 60–65 min, 3.12 and 3.13, 0 lost/overflow/stall | none reached | `late` 1–16 an hour, at moments other processes started |
| Memory | flat: 355 → 357 MB in 60 min | none | (an earlier probe that kept every sample grew 53 MB/h: the probe, not the graph) |
| Drift, two clocks (BlackHole → speakers), 2 × 60 min | no overflow, no drift loss | the PI controller rings (period ~1 min, integral saturating at ±1000 after each disturbance); queue 3–130 ms around 43 ms | nothing lost; `late` 9–16 an hour on the speakers |
| Block size 256 → 32 | all clean at Prefill 4, Device Buffer 10 ms (b256 83 ms, b128 72 ms, b64 64 ms) | Device Buffer 5 ms: b64 clean (35.5 ms); b256/b128/b32 1–2 `late`/min | Device Buffer 1 ms: hundreds to thousands of `late`/min, and the queue fills to 1 s |
| Prefill (Device Buffer 20 ms) | 1 at b256 and b128; 4 at b64 | 2 at b64 (3 stalls/min) | `stalls` (the flow's jitter beats a 2.7 ms prefill) |
| Load: hops (Mix to Mono) | 200 hops a block | not reached | callback p99 191 → 1210 µs (GIL contention), no loss |
| Load: subscribers / outputs | 32 Audio Events; 4 Device Outs | not reached | callback p99 → 1058 µs |
| Load: DSP | 16 384-tap FIR (numpy) a block | not reached | — |
| Load: slow pure-Python node | 5 ms a block | 6 ms a block (block period 5.33 ms) | `lost` 1155/min and stalls 16: the flow falls behind |
| GIL: one long hold a second | 5 ms | 20 ms (output `late` 17/min at a 20 ms buffer; input 2 % lost) | **input lost silently** (no counter), then output `late` |
| GIL: full `gc.collect()` | (2 M objects: 10 % lost) | — | 10 M objects (0.9 s each): 28 % input lost, callback max 197 ms |
| GIL: busy Python threads | 2 threads (callback p99 5 ms, 1 % lost) | 8 threads | 71 % input lost, callback p99 41 ms, output `late` 597/min |
| GIL: big imports | — | torch: one 5.4 s hold | false *silent* revive of the output; 202 blocks dropped |
| STT in the same process | Whisper small, 5 min, 0 lost/overflow/stall/late | — | — |
| Churn: 120 start/stop cycles, 966 live edits | no hang, no dead input, stop ≤ 1.1 s, 0 edit errors | — | — |
| Churn, one device | — | every start | input gone ~3 s per start ([#343](https://github.com/going-haywire/haywire/issues/343)); 25 % of clicks lost |
| Studio UI, tabs, meters | **not run** | | blocked: input opens hang (below) |
| Streams: 64 channels, 4 devices, in ≠ out | partly: 64-channel Lines ran an hour (dur-3.12, dur-3.13); in ≠ out ran two hours (drift) | | the rest blocked |
| Python 3.13 | duration hour: same as 3.12 | | sweeps blocked |
| Unplug and replug | not run | | needs a person and a USB device |

## The numbers

### Duration and memory (an hour each)

| Run | Python | Devices | lost | overflow | stalls | late | callback p50 / p99 / max (µs) | latency p50 (range) | RSS |
|---|---|---|---|---|---|---|---|---|---|
| dur-3.12 | 3.12.0 | BlackHole 64ch in and out, 20 ms | 0 | 0 | 0 | 5 | 68 / 364 / 26 151 | 156 ms (143–203) | probe-inflated |
| dur-3.13 | 3.13.17 | same | 0 | 0 | 0 | 1 | 70 / 432 / 46 591 | 157 ms (145–180) | 3 MB/h |
| drift-3.12 | 3.12.0 | BlackHole 2ch → MacBook speakers, 20 ms | 0 | 0 | 0 | 16 | 63 / 285 / 9 807 | — | probe-inflated |
| mem-3.12 | 3.12.0 | same, constant-memory probe | 0 | 0 | 0 | 9 | 60 / 279 / 16 349 | — | **0.02 MB/h** |

Callback gaps: p99 10.7 ms everywhere. Core Audio runs BlackHole's input in 512-frame cycles and calls the 256-frame callback twice in each. Input delivered over the hour: 47 993 frames/s (mem-3.12, two devices) against 48 000.

The disturbances in dur-3.12 and drift-3.12 (latency up to 203 ms, queue to 130 ms, `late`) came at the same minutes in both runs (25, 41, 54, 61), each when another soak process started. The cause was not isolated; see the plot `results/hour-runs.png`.

### Block size and ring (BlackHole 16ch, input and output on one device)

| Block | Prefill | Device Buffer | lost | overflow | stalls | late | latency p50 |
|---|---|---|---|---|---|---|---|
| 256 | 8 / 4 / 2 / 1 | 20 ms | 0 | 0 | 0 | 0 | 160 / 136 / 123 / 112 ms |
| 256 | 4 | 10 / 5 / 1 ms | 0 | 0 | 0 | 0 / 2 / **7792** | 83 / 52 / — (queue full: 1 s) |
| 128 | 8 / 4 / 2 / 1 | 20 ms | 0 | 0 | 0 | 0 | 133 / 122 / 108 / 92 ms |
| 128 | 4 | 10 / 5 / 1 ms | 0 | 0 | 0 | 0 / 2 / **1493** | 72 / 42 / — |
| 64 | 8 / 4 / 2 / 1 | 20 ms | 0 | 0 | 0 / 0 / **3 / 3** | 0 / 0 / 2 / 1 | 124 / 110 / 81 / 79 ms |
| 64 | 4 | 10 / 5 / 1 ms | 0 | 0 | 0 | 0 / **0** / **168** | 64 / **35.5** / — |
| 32 | 8 / 4 / 2 / 1 | 20 ms | 0 | 0 | 0 | 0 / 2 / 0 / 1 | 108 / 72 / 79 / 69 ms |
| 32 | 4 | 10 / 5 / 1 ms | 0 | 0 | 2 / 0 / 0 | 6 / 1 / **105** | 44 / 31.5 / — |

The Device Buffer sets the latency, through PortAudio's blocking ring (#342): the measured device period follows it (960 frames at 20 ms, 480 at 10, 240 at 5). Block size and Prefill matter less.

### GIL pressure (input BlackHole 16ch → output MacBook speakers, Device Buffer 20 ms, two devices)

| Load from other threads | input lost | overflow | lost | stalls | late/min | callback p99 / max (µs) | GIL wait max |
|---|---|---|---|---|---|---|---|
| none | 0.4 % | 0 | 0 | 0 | 0 | 279 / 1 406 | 19 ms |
| hold 5 ms each second | 0.4 % | 0 | 0 | 0 | 0 | 335 / 4 193 | 25 ms |
| hold 20 ms | 2.1 % | 0 | 0 | 0 | 17 | 376 / 17 846 | 30 ms |
| hold 50 ms | 5.2 % | 0 | 0 | 0 | 69 | 367 / 9 219 | 63 ms |
| hold 100 ms | 10.1 % | 0 | 0 | 0 | 102 | 367 / 4 371 | 124 ms |
| hold 200 ms every 2 s | 11.2 % | 0 | 0 | 0 | 52 | 376 / 3 693 | 266 ms |
| hold 500 ms every 3 s | 19.6 % | 0 | 0 | 0 | 33 | 376 / 11 500 | 712 ms |
| `gc.collect()` 2 M objects every 2 s | 10.1 % | 0 | 0 | 0 | 50 | 412 / 63 897 | 257 ms |
| `gc.collect()` 10 M objects every 3 s | 28.3 % | 0 | 0 | 0 | 49 | 923 / 196 647 | 1 067 ms |
| 2 busy Python threads | 1.1 % | 0 | 0 | 0 | 0 | 5 070 / 14 749 | 13 ms |
| 8 busy Python threads | **70.6 %** | 0 | 0 | 0 | 597 | 41 210 / 83 707 | 72 ms |
| imports (torch, scipy.signal) | 1.3 % | 0 | 0 | 0 | 0 | 412 / 50 925 | 207 ms |
| hold 50 ms, blocks of 64 | 4.8 % | 0 | 0 | 0 | 76 | 376 / 55 939 | 59 ms |

The same sweep on one device for both directions had a dead input in 3 of 13 runs (#343). In its imports run, torch held the GIL for 5.4 s at once: the output Line was judged silent and reopened, and 202 blocks were dropped ([#344, comment](https://github.com/going-haywire/haywire/issues/344#issuecomment-7394335956)).

### Load in the graph (Device Buffer 300 ms, the default; latency ~763 ms, #342)

| Load | lost | overflow | stalls | late | callback p50 / p99 (µs) |
|---|---|---|---|---|---|
| none | 0 | 0 | 0 | 0 | 38 / 191 |
| 10 / 50 / 200 Mix to Mono hops | 0 | 0 | 0 | 0 | 41–48 / 332 / 544 / 1 210 |
| 4 / 16 / 32 Audio Events (2 hops each) | 0 | 0 | 0 | 0 | 39–61 / 368 / 793 / 1 058 |
| 4 Device Outs | 0 | 0 | 0 | 0 | 30 / 200 |
| FIR 512 / 4 096 / 16 384 taps | 0 | 0 | 0 | 0 | 31–41 / 96–149 |
| pure-Python node 1 / 3 / 5 ms a block | 0 | 0 | 0 | 0 | 36–43 / 865 / 1 189 / 1 190 |
| pure-Python node 6 ms a block | **1155** | 0 | **16** | 4 | 38 / 1 733 |

The callback does the same work in every row. Its p99 grows with the load because it waits for the GIL after each C call.

### Churn and edits

| Run | Result |
|---|---|
| 50 cycles, 3 s on / 0.2 s off (two devices) | no hang, no silent start, no dead input; stop ≤ 1.09 s |
| 50 cycles, 1 s on / 0.05 s off (two devices) | same; stop ≤ 0.99 s |
| 20 cycles on one device | no hang; 25 % of clicks missing, the ~3 s input gap after each start (#343) |
| an edit every 0.5 s / 0.05 s (add a node and an edge, remove them) | 102 / 864 edits, 0 errors, 0 lost/overflow/stall/late |

### Speech to text in the same process

The haybale-speech demo graph (Device In → Audio Event → Clip Segmenter → Clip Event → Transcribe → Print), with the loop path beside it. The loopback plays the *quick brown fox* fixture every 6 s.

| Run | utterances → texts | end of speech → text, median (first, with model load) | Transcribe | audio path |
|---|---|---|---|---|
| blocks of 256, 5 min | 34 / 35 | **1.87 s** (11.5 s) | 1.52–1.62 s | 0 lost/overflow/stall/late |
| blocks of 64, 3 min | 20 / 21 | 1.84 s (11.6 s) | 1.52–1.58 s | 0 lost/overflow/stall/late |

1.87 s is the 0.5 s hang-over, about 1.55 s of Whisper small on the CPU, and about 0.1 s in the flow. Every text was right. Transcribe runs in its own flow, and it did not disturb the audio flow beside it.

## Bugs found

| Issue | What | Severity |
|---|---|---|
| [#342](https://github.com/going-haywire/haywire/issues/342) | macOS: Device Out plays 3–5× the Device Buffer (PortAudio's blocking ring); 300 ms → 0.77 s | latency, wrong status figure |
| [#343](https://github.com/going-haywire/haywire/issues/343) | macOS: Device Out opening on Device In's device stops the input (AUHAL -50); ~3 s gap at every start; dead for good in ~10 % of starts (the revive runs once) | input lost, silently |
| [#344](https://github.com/going-haywire/haywire/issues/344) | Device In loses input under GIL load and its counters say 0; a long hold makes a false *silent* revive | input lost, silently |
| not filed yet | Input opens hang system-wide since the studio's first Device In (below) | blocks the studio |

The drift controller's ringing (the integral saturating at ±1000 after each disturbance) is noted here, not filed: it lost nothing in two hours.

## Not measured, and why

At about 00:16 the worktree's studio (a launchd job since #341) started the soak graph. Device In's open hung (`.haywire/studio.log`: `Runner for group_flow_BeginPlayEventNode… did not exit within 2.0s of a kill; abandoned`). Since then every input open on this Mac hangs in `Pa_OpenStream`, from any process, the built-in microphone included, while outputs open. Recovering it needs the owner (a permission prompt, or a Core Audio restart). That blocked the studio axis (UI, graph viewer, meters fold-out, several tabs), the rest of the streams axis, and the 3.13 sweeps. Unplug and replug needs a USB device and a person.

## Recommendation on #323

**Worth it, for input integrity under load rather than for latency.**

- **At rest, Python callbacks are good enough.** Four hours, two interpreters, nothing lost. A callback of 60–70 µs (p99 under 0.5 ms) is a tenth of a 5.33 ms block.
- **The GIL is the failure, and it is silent.** Every millisecond another thread holds the GIL, the input loses about a millisecond of audio. Nothing counts it. The studio does exactly this: collections at a run's stop, imports when libraries load (a 5.4 s hold here), UI work, and graphs whose flows run Python. On this Mac the input fails before the output does. A C callback that copies into a lock-free ring, as #323 proposes, keeps the input whole for as long as the ring is deep, and Python catches up after the hold.
- **Latency comes second.** The output's real latency is set by PortAudio's blocking ring (#342), which a callback output (C or Python) avoids. Measured: 20 ms asked gives 20 ms with a callback against 63–105 ms blocking. #342 (a) gets most of this without C. Between the Line and the device, Haywire adds about 9 ms at the best clean setting (35.5 against 26.7 ms).
- **Before #323, at small cost:**
  1. count the lost input (#344, in `InputLine._on_audio`) so users see it;
  2. fix #343 (one device both ways);
  3. #342 (a).

  These three remove most of what the soak found that users feel today, and they make #323's gain measurable with this harness.
- **Not covered here:** Linux (JACK on PipeWire, where #323's other reason, the cancel hang, lives) and Windows. The harness runs there with a loopback device (README); the GIL axis is the one to repeat.
