# Audio soak: live audio pushed to its limits (haywire#232, part 3)

Date: 2026-12-03/04 · Branch: `test/audio-soak` · Issue: [#232](https://github.com/going-haywire/haywire/issues/232) (part 3) · For: [#323](https://github.com/going-haywire/haywire/issues/323) · Harness: [workbench/playground/audio-soak/](../playground/audio-soak/README.md)

| Status | landed; measured on macOS (Core Audio through PortAudio), Python 3.12 and 3.13, every axis but unplug and replug (skipped on macOS by the owner); on Linux (JACK on PipeWire), Python 3.12, the GIL sweep and an hour at rest (2026-12-05, [#364](https://github.com/going-haywire/haywire/pull/364)); the macOS GIL sweep on the C input callback and on the forced Python one (2026-12-06, #323 slice 2); the GIL sweep, latency and one-device runs on the C output callback (2026-12-06, #323 slice 3) |
|---|---|
| Landed in | [#345](https://github.com/going-haywire/haywire/pull/345) (harness and results, `workbench/playground/audio-soak/`); the bugs it found fixed in [#347](https://github.com/going-haywire/haywire/pull/347) (#344), [#348](https://github.com/going-haywire/haywire/pull/348) (#343), [#350](https://github.com/going-haywire/haywire/pull/350) (#342); [#323](https://github.com/going-haywire/haywire/issues/323) still open; ADR 0102, `docs/haybale/audio/audio-arch.md` |

## Summary

- **At rest the Python callbacks hold.** Four hour-long runs on Python 3.12 and 3.13 lost no block: 0 lost, 0 overflow, 0 stalls, and no drift overflow. Memory stayed flat (0.02 MB/h). The input callback takes 60–70 µs at p50 and 280–430 µs at p99. Latency held at 156 ms ± 10 ms with the owner's 20 ms Device Buffer. The only events were 1–16 `late` an hour, at moments when other soak processes started.
- **Under GIL load, input is lost silently.** Any thread of the process that holds the GIL stalls PortAudio's input callback, and Core Audio drops the cycles it missed without flagging them. The share of input lost tracks the time the GIL is held: 2 % at 20 ms holds, 10 % at 100 ms, 28 % with full collections of 10 M objects, and **71 % with 8 busy Python threads**. Device In's `overflow` and `lost` stay at 0 throughout ([#344](https://github.com/going-haywire/haywire/issues/344)). At a 20 ms Device Buffer the output drops out from 20 ms holds on (`late`). Importing torch held the GIL for 5.4 s at once and caused a false *silent* revive.
- **Latency is mostly PortAudio's blocking ring, not Haywire.** A Device Buffer of 20 ms gives 63–105 ms on Core Audio, and 300 ms (the default for a device not added) gives 0.77 s ([#342](https://github.com/going-haywire/haywire/issues/342)). End to end through a graph: 763 ms at the defaults, 156 ms at a 20 ms buffer, and **35.5 ms at best clean** (blocks of 64, Prefill 4, Device Buffer 5 ms). A raw PortAudio passthrough measures 26.7 ms.
- **One device for both directions loses its input** at every start for about 3 s, and in 5 of about 45 starts for good ([#343](https://github.com/going-haywire/haywire/issues/343)). That covers a USB headset or an audio interface on macOS.
- **The graph is not the limit.** 200 hops, 32 subscribers, 4 Device Outs and 16k-tap FIRs ran clean. A pure-Python node fails exactly at the block period (6 ms on a 5.33 ms block). Churn (120 start/stop cycles, 966 live edits) and speech to text in the same process ran clean.
- **The studio and wider streams hold too.** In the studio, with the graph shown in 4 browser tabs or with the Audio Devices meters streaming, 601 of 604 clicks came back and every counter read 0 (studio CPU 18–21 %). 64 channels, 4 Device Ins on one device, 3 across two devices, and the microphone in with BlackHole out all ran clean.
- **Python 3.13 behaves like 3.12** on every sweep: the same block-size edges, the same 6 ms slow-node limit, and the same silent input loss under GIL load (65 % with 8 busy threads, 29 % with 10 M-object collections).
- **Linux, JACK on PipeWire, loses input the same way** (2026-12-05): 9.1 % at 100 ms holds, 40.6 % with 10 M-object collections, 50.1 % with 8 busy threads, counters at 0; its output does not drop out under holds, and an hour at rest is clean at 100 ms end to end. See *Linux: JACK on PipeWire*.
- **The C input callback (#323 slice 2) loses no input below its 2 s ring** (2026-12-06): 0.0 % at every hold, collection and busy-thread load where Python's lost up to 36 %, the torch import's 3.1 s beyond the ring counted to the frame. Device Out then held the late input (its queue at ~1 s after the first long hold); it now drops a burst beyond its prefill, counted, and stays at ≤ 91 ms. See *macOS: the C input callback*.
- **The C output callback (#323 slice 3)** (2026-12-06): output `late` under holds is the same as Python's (a hold longer than the Device Buffer empties any ring), stalls go to 0, and latency drops, most where the Device Buffer is large (300 ms: 120 against 399 ms) and at best clean (29.8 against 37.9 ms). One device both ways misses 27–48 ms of input once, when the output opens, counted, where it missed ~3 s. See *macOS: the C output callback*.
- **#323: worth it, for input integrity rather than for latency.** See *Recommendation on #323*.

## Machine and method

MacBook Pro M1 Max, 64 GB, macOS 27.2.1, PortAudio V19.7.0-devel (sounddevice 0.5), Python 3.12.0 and 3.13.17, haywire at `5ed952e49` plus the harness. haybale-speech at `24e5004` (its `origin/master`; the umbrella's checkout is five merges behind), Whisper small.

The graphs run headless with the Interpreter, in a process of their own (`soak.py`). Default graph: Begin Play → Device In ← Audio Event → Device Out, with Device In recording channel 16 of BlackHole 16ch and Device Out playing on channels 1–2. A loopback process plays a click on channel 16 every second and finds it again on channel 1, sample-exact, for the end-to-end latency (input through Device In, the graph and Device Out to the output). Every second the harness records:

- the PortAudio input callback's time, the gap between calls and PortAudio's lag;
- a 1 ms sleeper's oversleep (the GIL's wait);
- Device In's and Device Out's counters, and the drift FIFO and its integral;
- CPU and RSS.

Input loss (`in_short_pct` in the sweep tables) is the input callbacks that arrived after the first 10 s, times their frames, against 48 kHz. Details and traps are in the [harness README](../playground/audio-soak/README.md). Runs are 1 minute unless the table says otherwise. Results: `workbench/playground/audio-soak/results/*.md`, a table per sweep, and `*.summary.json` for the runs without one (the hour runs and the studio runs). The per-run files of the sweeps stay local.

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
| Studio UI, graph in 1 or 4 tabs, meters | 3 min each: 0 lost/overflow/stall/late, 1–2 clicks of ~200 missing | not reached | — (CPU 18 % → 21 % with meters) |
| Studio, first start after the loopback opened | — | 2 of 4 starts | Device In dead after its revive (#343) until the graph was restarted |
| Streams: 64 channels, 4 Device Ins, two devices in, mic in | all clean, 2 min each; 64-channel Lines also an hour (dur-3.12, dur-3.13); in ≠ out two hours (drift) | not reached | callback p99 610 µs with 4 Device Ins |
| Streams: 64 channels, one device both ways | — | at start | input dead (#343) |
| Python 3.13 | duration hour, blocks, load, GIL (one and two devices): same as 3.12 | same as 3.12 | same as 3.12 |
| Unplug and replug | not run | | skipped on macOS (owner's decision) |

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

### Studio (worktree studio as a launchd job; BlackHole 64ch, Device Buffer 300 ms; 3 min each)

The graph runs in the studio (`graphs/soak_loop_64ch.haywire`, opened and started through Farmhand). `studio_soak.py` opens headless Chromium tabs signed in to it, shows the running graph in each (from the Haystack panel), and with `--meters` opens the Audio Devices panel, folds out System default and presses *Listen*, so its meters stream (the microphone, metered only). The loopback probe runs beside it.

| Run | clicks back | latency p50 (range) | studio CPU mean / max | studio RSS |
|---|---|---|---|---|
| 1 tab, graph shown | 190 / 190 | 785 ms (747–834) | 17.8 / 21.6 % | 376 MB, flat |
| 4 tabs, graph shown | 216 / 217 | 783 ms (774–819) | 18.2 / 22.2 % | 378 MB, flat |
| 1 tab, graph shown, meters streaming | 195 / 197 | 779 ms (776–833) | 21.4 / 26.8 % | 381 MB, flat |

Device In and Device Out read `lost 0, overflow 0` and `stalls 0, late 0, dropped 0` after all three, and the error ledger stayed empty. Latency is the 300 ms Device Buffer of a device not added (#342). A first set of runs whose tabs showed the file tree instead of the graph gave the same figures (`results/studio-nograph-*`). *Listen* lets go of the microphone when its tab closes.

Twice, the graph's first start after the loopback process opened BlackHole 64ch left Device In dead (`Lost the input device … opened again to revive it`, AUHAL `-50` then `-10863`). The output played on. Stopping and starting the graph brought it back both times. This is #343's second half: one revive, then nothing.

### Streams (Python 3.12, 2 min each, Device Buffer 300 ms)

| Run | lost | overflow | stalls | late | clicks | callback p50 / p99 / max (µs) |
|---|---|---|---|---|---|---|
| channel 16 of BlackHole 16ch | 0 | 0 | 0 | 0 | 117 / 121 | 44 / 279 / 1 208 |
| all 64 channels of BlackHole 64ch, output on BlackHole 16ch | 0 | 0 | 0 | 0 | — | 77 / 507 / 10 041 |
| 4 Device Ins on BlackHole 16ch | 0 | 0 | 0 | 0 | 117 / 121 | 60 / 610 / 11 205 |
| 3 Device Ins, two on BlackHole 64ch | 0 | 0 | 0 | 0 | 117 / 121 | 57 / 343 / 5 315 |
| MacBook microphone in, BlackHole 16ch out | 0 | 0 | 0 | 0 | — | 15 / 27 / 1 929 |
| channel 64 of BlackHole 64ch, output on the same device | input dead after 28 blocks (#343) | | | | — | |

A first run of the multi-input rows started only the last Device In: the harness had wired Begin Play's `exec` to every Device In's Start. A sequence outlet takes one edge, but `create_edge_wrapper` accepted all three and only one fired, with nothing logged. The harness now chains them (Started → Start). Noted here, not filed.

### Python 3.13

Every 3.13 sweep ran (`results/*-3.13*.md`): blocks, load, GIL on one device and on two. The edges match 3.12 within run-to-run noise. Blocks: Device Buffer 1 ms fails at every block size; at 5 ms every block size had 1–5 `late` a minute (b64: 35.8 ms, 1 stall, 4 late, where 3.12 was clean), and 10 ms is clean from b256 to b64 (b64: 64.1 ms). Load: the slow node fails at 6 ms (`lost` 1132). GIL on two devices, input lost (3.12 → 3.13): 20 ms holds 2.1 → 2.1 %, 100 ms 10.1 → 10.4 %, gc 10 M 28.3 → 29.2 %, 8 busy threads 70.6 → 65.4 %. Device In's `lost` and `overflow` read 0 in every row on both (#344). 3.13's GIL is the same lock; only a free-threaded build would change this, and it was not measured. Churn and speech were not repeated on 3.13.

## Linux: JACK on PipeWire (#323, slice 0)

Run by the owner on 2026-12-05 with `linux_run.sh` (results: [`results/linux-2026-12-05/`](../playground/audio-soak/results/linux-2026-12-05/)). Machine: Intel i7-7700K, 8 cores, 32 GB, Omarchy (Linux 7.2.15), PipeWire 1.6.9 at 48 kHz and a quantum of 1024 (its default, left as it was), Python 3.12.12, haywire at `80be3cb29`. Device In and Device Out run through JACK on PipeWire (`paths: jack`) on a PipeWire virtual source, `soak-loop`, that passes what is played into it back as its input: the same graph and channels as on macOS (Device In on channel 4, Device Out on 1–2, the click on 4 and found again on 1), Device Buffer 20 ms. Input loss is counted at `InputLine._on_audio` here (frames that reached the Line against 48 kHz); on PortAudio this gives the same figures as the macOS tables (checked on the Mac: base 0.1, hog100 9.4, busy8 35.5 %).

**The before column for #323, Linux row: the input is lost under GIL load as on macOS, and Device In's counters stay at 0 (#344 holds on JACK).** The output does not drop out under holds as it does on macOS: JACK's output plays from a ring a callback reads, so `late` stays 0 up to 500 ms holds.

| Load from other threads | input lost, Linux | (macOS, two devices) | `late`/min | stalls | clicks back | callback p99 / max (µs) | GIL wait max |
|---|---|---|---|---|---|---|---|
| none | 0.0 % | 0.4 % | 0 | 0 | 60/61 | 531 / 4 420 | 60 ms |
| hold 5 ms each second | 0.0 % | 0.4 % | 0 | 0 | 60/61 | 507 / 3 752 | 74 ms |
| hold 20 ms | 0.0 % | 2.1 % | 0 | 0 | 60/61 | 519 / 1 424 | 79 ms |
| hold 50 ms | 3.4 % | 5.2 % | 0 | 0 | 59/61 | 684 / 72 865 | 89 ms |
| hold 100 ms | 9.1 % | 10.1 % | 0 | 0 | 55/61 | 861 / 71 307 | 204 ms |
| hold 200 ms every 2 s | 14.5 % | 11.2 % | 0 | 0 | 52/61 | 861 / 6 532 | 452 ms |
| hold 500 ms every 3 s | 22.7 % | 19.6 % | 0 | 0 | 46/61 | 624 / 80 818 | 1 034 ms |
| `gc.collect()` 2 M objects every 2 s | 14.0 % | 10.1 % | 0 | 0 | 53/61 | 5 821 / 60 749 | 352 ms |
| `gc.collect()` 10 M objects every 3 s | 40.6 % | 28.3 % | 0 | 2 | 41/62 | 4 624 / 308 329 | 1 717 ms |
| 2 busy Python threads | 6.4 % | 1.1 % | 41 | 23 | 54/61 | 26 002 / 44 569 | 60 ms |
| 8 busy Python threads | **50.1 %** | 70.6 % | 402 | 1 | 16/61 | 88 105 / 141 394 | 121 ms |
| imports (torch, scipy.signal, sklearn, pandas, transformers) | 29.0 % | 1.3 % (torch, scipy only) | 0 | 1 | 47/61 | 2 541 / 26 284 | 7 762 ms |
| hold 50 ms, blocks of 64 | 2.7 % | 4.8 % | 8 | 816 | 39/61 | 767 / 74 311 | 84 ms |

`overflow`, `lost` and `missed` read 0 in every row. The input loss follows the time the GIL is held, as on macOS: below one JACK period (21.3 ms) nothing is lost, above it about the held time. The imports row is not comparable to macOS: it imported five libraries; the longest import took 18 s and held the GIL up to 7.8 s at once. Blocks of 64 with Prefill 4 stall on a 1024-frame period whatever the load: the flow gets 16 blocks at once every 21 ms, more than the prefill covers (a setting, not a GIL effect).

**Hour at rest** (`dur-linux-3.12`, Prefill 8): 60 min, 0 lost / overflow / stalls / late, 3601 of 3601 clicks back, end-to-end latency 100 ms p50 (86–111 ms; 99–101 ms after the first 10 minutes), callback 130 / 507 / 6 512 µs (p50 / p99 / max, for 1024 frames, four blocks), callback gap max 28 ms, GIL wait max 62 ms, CPU 6 %, RSS 347 → 354 MB (2.7 MB/h), drift integral within ±60 after the first 10 minutes. Device Out's queue 14–57 ms.

**What it says for decision O** (the C-callback design, on `docs/audio-c-callbacks-design`): Linux loses input the way macOS does, a little less at short holds and more under large collections; the JACK path does not lose more. By the design's rule this keeps its recommendation, O-b (PortAudio first, JACK second). The rows above are the JACK slice's before.

To repeat it, on the Linux machine in a checkout of this branch: `workbench/playground/audio-soak/linux_run.sh` (about 1 h 40 min; `--quick` for a try with 10 s runs). It adds one PipeWire virtual device for the run and removes it at the end, also on Ctrl-C or an error; nothing in PipeWire's configuration changes and nothing is installed (the script's header, the [harness README](../playground/audio-soak/README.md#linux)). It ends by printing the `git add`, `commit` and `push` lines for `workbench/playground/audio-soak/results/linux-<date>/`.

## macOS: the C input callback (#323, slice 2)

Run on 2026-12-06 on the same Mac, Python 3.12.0, haybale-audio on `feat/audio-rt-input` with
haywire-audiocore 0.0.1. It is the GIL sweep twice on one install: **C** with the C input callback,
**Python** with `soak.py --python-callbacks` (the Audio setting *Python callbacks*). Input is BlackHole
16ch, output BlackHole 2ch (two devices, nothing aloud), Device Buffer 20 ms, 1 min a run. Tables:
[`results/gil-3.12-c.md`](../playground/audio-soak/results/gil-3.12-c.md),
[`results/gil-3.12-py.md`](../playground/audio-soak/results/gil-3.12-py.md). The output is still
Python's in both (slice 3).

**Input: below the 2 s ring the C path loses nothing, and the one hold above it is counted
exactly.** The *after* rows of the design's measurement plan for the input are met.

| Load from other threads | input lost, C | missed, C | input lost, Python | before (2026-12-04) | C callback max | ring high water | `late`/min C · Python | output queue C · Python |
|---|---|---|---|---|---|---|---|---|
| none | 0.0 % | 0 | 0.0 % | 0.4 % | 8 µs | 32 ms | 5 · 2 | 31 · 44 ms |
| hold 5 ms each second | 0.0 % | 0 | 0.0 % | 0.4 % | 15 µs | 64 ms | 3 · 6 | 64 · 79 ms |
| hold 20 ms | 0.0 % | 0 | 1.6 % | 2.1 % | 15 µs | 53 ms | 49 · 52 | 536 · 12 ms |
| hold 50 ms | 0.0 % | 0 | 5.0 % | 5.2 % | 11 µs | 75 ms | 57 · 49 | 1 000 · 2 ms |
| hold 100 ms | 0.0 % | 0 | 10.8 % | 10.1 % | 8 µs | 149 ms | 51 · 54 | 972 · 27 ms |
| hold 200 ms every 2 s | 0.0 % | 0 | 11.6 % | 11.2 % | 11 µs | 288 ms | 36 · 31 | 955 · 1 ms |
| hold 500 ms every 3 s | 0.0 % | 0 | 20.0 % | 19.6 % | 22 µs | 811 ms | 31 · 20 | 981 · 3 ms |
| `gc.collect()` 2 M objects every 2 s | 0.0 % | 0 | 8.9 % | 10.1 % | 13 µs | 235 ms | 61 · 51 | 989 · 32 ms |
| `gc.collect()` 10 M objects every 3 s | 0.6 % | 0 | 25.0 % | 28.3 % | 15 µs | 1 035 ms | 41 · 41 | 965 · 24 ms |
| 2 busy Python threads | 0.0 % | 0 | 0.1 % | 1.1 % | 11 µs | 32 ms | 1 · 2 | 45 · 37 ms |
| 8 busy Python threads | 0.0 % | 0 | 35.8 % | 70.6 % | 17 µs | 128 ms | 1 399 · 1 866 | 1 000 · 53 ms |
| imports (torch, scipy.signal, sklearn, pandas, transformers) | 6.2 % | 3 120 ms | 0.4 % | 1.3 % | 15 µs | 2 000 ms | 108 · 13 | 982 · 55 ms |
| hold 50 ms, blocks of 64 | 0.0 % | 0 | 4.4 % | 4.8 % | 21 µs | 64 ms | 53 · 54 | 986 · 8 ms |

How the input lost is read here: the rate of frames that reached `InputLine._on_audio` after the first
10 s, as the slope of their running count against the time of each sample, against 48 kHz (imports:
the total over the window, since its one loss is real and a slope spreads it). The
sweep tables' `in_short_pct` divides the total by the window instead, and so on the C path counts
what is still in the ring when the window closes as lost: 0.5 % at 200 ms holds, 1.4 % at 500 ms,
2.2 % at 10 M-object collections, each about one hold's worth (the frames the device delivered,
`frames_delivered`, match the Line's count once the ring is read). The C callback's own counts agree:
`ring_dropped` and `adc_missed` are 0 in every C row but imports, and its frames run at 48 kHz within
±0.05 % in every row (0.28 % at gc 10 M, where the sampler's own timestamps wait for 1 s holds).

- **The torch import** held the GIL for 5.1 s at once (imports in 11.2 s): the ring dropped 149 760
  frames (3.12 s), and Device In's `missed` says 3 120 ms, the measured shortfall to the frame. No
  *silent* revive: the Line saw the device deliver throughout. (The Python run's imports held the GIL
  for 0.28 s only, its modules already in the file cache: not comparable.)
- **The C callback** takes 8–22 µs at most under every load (target: ≤ 50 µs at 64 channels; this is
  one channel of 16 recorded, the callback copies all 16), against 1.2–645 ms for the Python callback
  under the same loads.
- **Device In's counters** read `lost` 0 and `overflow` 0 in every row on both paths.

**Output: the input the C path keeps now reaches Device Out late, and Device Out keeps it.** After
the first hold of 20 ms or more, Device Out's queue sits at about 1 s (its capacity; target 43 ms)
for the rest of the run, where on the Python path it stays at 2–55 ms: the input lost there never
reaches the output. So a live passthrough (Device In → Device Out) plays about 1 s late after the
first long GIL hold, on the C path only. The output Line is still Python's (blocking writes), so its
`late` under holds is the same on both paths (31–61/min); 8 busy threads give 1 399 (C) and 1 866
(Python) a minute. The output rows of the measurement plan are slice 3's.

**Fixed: Device Out drops a burst beyond its prefill** (owner's decision 1a on #375). A burst that
runs Device Out's queue more than its prefill (at least 50 ms) above it drops the oldest audio down
to the prefill, counted in `dropped_frames`. The C sweep again with it (`results/gil-3.12-c-trim.md`):

| step | Device Out queue, p50 / max (ms) | dropped (frames) | stalls | late |
|---|---|---|---|---|
| base | 48 / 60 | 0 | 0 | 0 |
| hog 20 ms | 43 / 83 | 7 431 | 0 | 37 |
| hog 100 ms | 53 / 90 | 200 209 | 0 | 48 |
| hog 500 ms | 45 / 89 | — | 0 | 26 |
| gc 10 M | — | — | 1 | 38 |
| 8 busy threads | 44 / 91 | 595 956 | 17 | 1 848 |
| imports | 53 / 78 | 28 235 | 0 | 47 |
| hog 50 ms, block 64 | 11 / 48 | 58 668 | 6 | 49 |

The queue stays at or below 91 ms in every run, where it sat at ~1 s; input loss is unchanged (0 %).
(— : the probe's window did not hold the count.) The two runs with stalls are those where the
output itself starves (8 busy threads; a 5 ms prefill at block 64): the 1 s backlog hid them before,
now they show. They are the output Line's, slice 3's.

## macOS: the C output callback (#323, slice 3)

Run on 2026-12-06 on the same Mac, Python 3.12.0, haybale-audio on `feat/audio-rt-output` (commit
`c4e74ef7b`) with haywire-audiocore 0.0.1. Both directions now run on the C callbacks; **Python**
is `soak.py --python-callbacks` (the Audio setting *Python callbacks*), which now forces input and
output. The sweep tables gained an `out_path` column. Tables:
[`results/gil-3.12-out-c.md`](../playground/audio-soak/results/gil-3.12-out-c.md),
[`results/gil-3.12-out-py.md`](../playground/audio-soak/results/gil-3.12-out-py.md),
[`results/latency-3.12-out-c.md`](../playground/audio-soak/results/latency-3.12-out-c.md),
[`results/latency-3.12-out-py.md`](../playground/audio-soak/results/latency-3.12-out-py.md).

On the C path the Device Buffer is the output's ring (at least two periods of 256 frames, 10.7 ms),
and the device adds one period of its own: 20 ms holds 25.3 ms (`out_ms`), 5 and 10 ms hold the
floor of 16 ms.

### Output under GIL load (BlackHole 16ch in, BlackHole 2ch out, Device Buffer 20 ms)

| Load from other threads | `late`/min C · Python | stalls C · Python | input lost C · Python | C callback max |
|---|---|---|---|---|
| none | 4 · 10 | 0 · 0 | 0.0 · 0.1 % | 19 µs |
| hold 5 ms each second | 12 · 3 | 0 · 0 | 0.0 · 0.0 % | 16 µs |
| hold 20 ms | 52 · 39 | 0 · 8 | 0.0 · 1.1 % | 18 µs |
| hold 50 ms | 55 · 50 | 0 · 11 | 0.0 · 4.4 % | 28 µs |
| hold 100 ms | 49 · 47 | 0 · 11 | 0.0 · 10.3 % | 25 µs |
| hold 200 ms every 2 s | 25 · 32 | 0 · 7 | 0.0 · 10.5 % | 16 µs |
| hold 500 ms every 3 s | 20 · 25 | 0 · 3 | 0.0 · 19.9 % | 16 µs |
| `gc.collect()` 2 M objects every 2 s | 51 · 41 | 0 · 9 | 0.0 · 8.7 % | 11 µs |
| `gc.collect()` 10 M objects every 3 s | 43 · 32 | 0 · 8 | 0.0 · 28.4 % | 16 µs |
| 2 busy Python threads | 5 · 6 | 0 · 26 | 0.0 · 2.6 % | 16 µs |
| 8 busy Python threads | 1 420 · 1 245 | 7 · 179 | 0.0 · 48.7 % | 9 µs |
| imports (torch and others) | 104 · 31 | 0 · 10 | 7.2 % (3 525 ms, counted) · 2.8 % | 8 µs |
| hold 50 ms, blocks of 64 | 56 · 41 | 5 · 36 | 0.0 · 3.9 % | 12 µs |

(Input lost is the sweep's `in_missed_pct`; C callback max is the C input's.)

- **`late` is the same on both paths.** A hold longer than the Device Buffer empties any ring, C or
  PortAudio's; the C output keeps playing what its ring holds, then plays silence, counted once a
  dry spell as `late` (#349's rule unchanged). Only a larger Device Buffer rides out a longer hold.
- **Stalls go to 0** on the C path (Python: 3–36 a minute under holds, 179 with 8 busy threads):
  the feeder fills the ring whenever it has room, so Device Out's queue is not what runs out.
- **Input stays whole** on the C path (0.0 % in every row but imports, whose 5 s torch hold
  overflowed the 2 s ring and is counted in `missed`); with both directions forced to Python it
  loses as before (up to 48.7 %).
- Device Out's trim of a burst beyond its prefill (#375) holds its queue at 20–80 ms on the C path.

### Latency (one device, BlackHole 16ch both ways; clicks through the graph)

| Device Buffer | latency p50 C · Python | device holds (`out_ms`) C · Python | input missed at start C · Python | `late` C · Python |
|---|---|---|---|---|
| 300 ms | **120** · 399 ms | 305 · 416 ms | 27 · 648 ms | 0 · 0 |
| 100 ms | **99** · 129 ms | 105 · 110 ms | 32 · 494 ms | 0 · 0 |
| 50 ms | **85** · 90 ms | 55 · 55 ms | 27 · 471 ms | 0 · 0 |
| 20 ms | **52** · 55 ms | 25 · 27 ms | 48 · 50 ms | 0 · 3 |
| 10 ms | **49** · 55 ms | 16 · 27 ms | 37 · 44 ms | 5 · 2 |
| 5 ms | **47** · 56 ms | 16 · 27 ms | 37 · 38 ms | 2 · 2 |

- **On the C path the Device Buffer is a ceiling, not a delay.** The ring fills only as far as the
  flow's backlog, so latency follows Prefill and the input, and the Device Buffer caps what a burst
  can add: 300 ms plays at 120 ms, where the Python path (PortAudio's blocking ring) plays at 399 ms.
- **Below 20 ms the C path goes on getting shorter;** the Python path stops at about 27 ms of
  device (288-frame periods), as #342 found.
- **Best clean** (blocks of 64, Prefill 4, Device Buffer 5 ms): **29.8 ms** p50 (max 52.1 ms) on C,
  37.9 ms on Python, against 35.5 ms before (2026-12-04) and 26.7 ms for a raw PortAudio
  passthrough; 60 of 61 clicks back, 0 stalls, `late` 8 · 7. The ring's floor of two 256-frame
  periods (16 ms of device, against 27 ms on Python) is what is left between the two.

### One device both ways (#343, decision X)

Eight starts of one device both ways on the C path (the six latency runs, best clean and a smoke
run): the input missed 27–48 ms once, when the output opened, counted in Device In's `missed`
(`adc_missed`); it never had to be opened again and never stopped for good. On the forced Python
path it misses 38–50 ms at 20 ms and below and 471–648 ms above (#343's in-place reopen, ~0.5 s).
Before #343 (2026-12-04): about 3 s at every start, and 5 starts of about 45 lost the input for
good. Measured on BlackHole only; a USB interface was not tried.

## Bugs found

| Issue | What | Severity |
|---|---|---|
| [#342](https://github.com/going-haywire/haywire/issues/342) | macOS: Device Out plays 3–5× the Device Buffer (PortAudio's blocking ring); 300 ms → 0.77 s | latency, wrong status figure |
| [#343](https://github.com/going-haywire/haywire/issues/343) | macOS: Device Out opening on Device In's device stops the input (AUHAL -50); ~3 s gap at every start; dead for good in ~10 % of starts (the revive runs once); in the studio, 2 of 4 first starts | input lost, silently |
| [#344](https://github.com/going-haywire/haywire/issues/344) | Device In loses input under GIL load and its counters say 0; a long hold makes a false *silent* revive | input lost, silently |

The drift controller's ringing (the integral saturating at ±1000 after each disturbance) is noted here, not filed: it lost nothing in two hours.

## Not measured, and why

- **Unplug and replug**: skipped on macOS by the owner; it needs a person and a USB device.
- **Linux**: only the GIL sweep and an hour at rest (above, *Linux: JACK on PipeWire*); the other axes and the cancel stress were not run. **Windows**: the harness runs there with a loopback device (README).
- **Churn and speech on 3.13**, and a free-threaded build.

At about 00:16 on 2026-12-04, the studio's first Device In hung (`.haywire/studio.log`: `Runner for group_flow_BeginPlayEventNode… did not exit within 2.0s of a kill; abandoned`). After that every input open on this Mac hung in `Pa_OpenStream`, from any process, the built-in microphone included, while outputs opened. Input was back after the owner's step for it (answer a permission prompt, option 1a); Core Audio was not restarted. The studio, streams and 3.13 runs above ran afterwards. A throwaway launchd job opened the microphone and BlackHole inputs normally afterwards, so the studio running as a launchd job (#341) does not by itself stop inputs.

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
- **Linux (JACK on PipeWire) shows the same failure:** the GIL sweep loses input as on macOS (9.1 % at 100 ms holds, 50 % with 8 busy threads), counters at 0; at rest an hour is clean (*Linux: JACK on PipeWire*). #323's other Linux reason, the cancel hang, was not measured here. **Not covered:** Windows; the harness runs there with a loopback device (README).
