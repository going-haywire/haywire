# Audio regression check on macOS (#323, before slice 3 goes on)

Status: headless measurements done; listening round pending.

## Question

The owner heard Device Out on the MacBook Pro speakers get worse across PR #409's live-check rounds
(round 1: the C path ran dry; round 2 after `fe53827b1`: "even worse"). Is there a regression in
the code since v0.6.10, and where?

| | Commit | What it changed in Device Out |
|---|---|---|
| A | `0ba4f4b0d` v0.6.10 | the baseline |
| B | `fa7947253` #360 | health states, counters (#349) |
| C | `cecd27d18` #375 | C input callback; **burst trim** of Device Out's queue; Audio settings panel |
| D | `fe53827b1` #409 head | C output callback (`callback=C`); `python_callbacks` forces Python |

## How it was measured

The #360 tone test was run headless on each commit (the test is described in the
[#360 comment](https://github.com/going-haywire/haywire/pull/360#issuecomment-7455033394)). It uses the #409
live-check graph, built in code so that every commit gets it in its own format: Begin Play →
File Player (440 Hz, looped, 48 kHz stereo) → Audio Event → Device Out.

- **Run.** The soak environment (`make_env.sh 3.12`, rebuilt after each checkout) runs the
  graph with the Interpreter, as `soak.py` does. Each run lasts 60 s after a 3 s warm-up, and
  Device Out's counters are read once a second.
- **Device Buffer.** It is set per run, the way `soak.py` sets it (`device_out.device_buffer`).
- **Python path.** `--python-callbacks` sets `portaudio_system.rt_library` to `None`, as the
  Audio setting does.
- **Speakers.** The MacBook Pro Speakers play a quiet tone (-50 dBFS). No tone can be
  captured from them, so the counters are the measure.
- **BlackHole 16ch.** The tone is recorded back in a second process (two streams on one
  device in one process interfere), and gaps are counted where the sine's recurrence
  `x[n] − 2cos(ω)x[n−1] + x[n−2]` jumps.
  - The gap detector catches a 2 ms zero gap and a 500-sample skip in a synthetic signal.
  - On BlackHole, gaps track `late` one for one when nothing is trimmed: A at 20 ms counted
    9 `late` and 9 gaps.
- **Load.** The studio's UI holds the interpreter now and then; a headless run does not. To
  imitate that, a thread holds the GIL with a single C call (`math.factorial`, calibrated)
  for 30 ms or 80 ms, twice a second. A 1 ms ticker confirmed that the hold blocks other
  threads for its whole length.

Cells: `late` / dropped_frames in the 60 s; for BlackHole, also the gaps in the captured tone.
`late` is the device running dry (an audible click, as #360's tone test showed). dropped_frames
is `overruns`: the queue was full (A, B) or a burst was trimmed (C, D). "C, Python" is C with its
Python callbacks setting on, which only affects the input; C's output is always Python.

### No load

| Device, Device Buffer | A | B | C | C, Python | D, C path | D, Python |
|---|---|---|---|---|---|---|
| Speakers, 300 ms | 0 / 0 | 0 / 0 | 0 / 2457 | 0 / 2535 | 0 / 0 | 0 / 2574 |
| Speakers, 100 ms | 0 / – | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| Speakers, 40 ms | 11 / 0 | 8 / 0 | 5 / 2474 | 4 / 0 | 2 / 0 | 10 / 0 |
| Speakers, 20 ms | 7 / 0 | 10 / 0 | 2 / 0 | 3 / 0 | 2 / 0 | 11 / 0 |
| BlackHole, 300 ms | 0 / 0 · 0 gaps | 0 / 0 · 0 gaps | 0 / 2439 · 1 gap | 0 / 2447 · 1 gap | 0 / 0 · 0 gaps | 0 / 2482 · 1 gap |
| BlackHole, 100 ms | 0 / 0 · 0 gaps | 0 / 0 · 0 gaps | 0 / 2502 · 1 gap | 0 / 0 · 0 gaps | 0 / 2557 · 1 gap | 0 / 0 · 0 gaps |
| BlackHole, 40 ms | 0 / 0 · 0 gaps | 0 / 0 · 0 gaps | 1 / 0 · 2 gaps | 0 / 0 · 0 gaps | 0 / 0 · 0 gaps | 0 / 0 · 0 gaps |
| BlackHole, 20 ms | 9 / 0 · 9 gaps | 3 / 0 · 5 gaps | 2 / 0 · 2 gaps | 4 / 0 · 5 gaps | 7 / 2437 · 12 gaps | 13 / 2559 · 16 gaps |

### 30 ms GIL holds, twice a second

| Device, Device Buffer | A | B | C | C, Python | D, C path | D, Python |
|---|---|---|---|---|---|---|
| Speakers, 100 ms | 0 / 0 | 0 / 0 | 0 / 2500 | 0 / 0 | 0 / 2630 | 0 / 2647 |
| Speakers, 20 ms | 120 / 96617 | 124 / 97128 | 118 / 144212 | 112 / 139411 | 114 / 198573 | 122 / 147078 |
| BlackHole, 100 ms | 0 / 0 · 0 gaps | 0 / 0 · 0 gaps | 0 / 2637 · 1 gap | 1 / 7539 · 4 gaps | 0 / 2653 · 1 gap | 0 / 2480 · 1 gap |
| BlackHole, 20 ms | 118 / 149884 · 397 gaps | 114 / 128628 · 380 gaps | 128 / 177895 · 293 gaps | 117 / 179606 · 281 gaps | 122 / 203166 · 302 gaps | 128 / 178213 · 292 gaps |

### 80 ms GIL holds, twice a second

| Device, Device Buffer | A | B | C | C, Python | D, C path | D, Python |
|---|---|---|---|---|---|---|
| Speakers, 100 ms | 103 / 104547 | 102 / 14238 | 108 / 198966 | 109 / 182346 | 82 / 119587 | 113 / 240732 |
| Speakers, 40 ms | 102 / 388950 | | | | 99 / 319909, 99 / 327421 | |
| BlackHole, 100 ms | 0 / 0 · 0 gaps (an outlier) | 87 / 50340 · 247 gaps | 88 / 147173 · 246 gaps | 82 / 89440 · 203 gaps | 89 / 121744 · 240 gaps | 81 / 104580 · 197 gaps |
| BlackHole, 40 ms | 99 / 336208 · 351 gaps | | | | 100 / 332483 · 294 gaps, 99 / 330060 · 301 gaps | |

### What the queue does under load (speakers, final status)

| | A | B | C | D, C path | D, Python |
|---|---|---|---|---|---|
| 30 ms holds, 20 ms buffer | queue 995 ms | 1039 ms | 84 ms | 107 ms | 76 ms |
| 80 ms holds, 100 ms buffer | queue 994 ms | 1100 ms | 111 ms | 137 ms | 111 ms |

## Findings

1. **No regression in how often Device Out runs dry.** At the same Device Buffer and load,
   A through D count about the same `late`:
   - with no load, 2–11 a minute at 20–40 ms and none at 100 ms or more;
   - with 30 ms holds, about 120 a minute at 20 ms and none at 100 ms;
   - with 80 ms holds, about 80–110 a minute even at 100 ms.

   With no load, D's C path counts the fewest on the speakers (2 a minute at 20 and 40 ms,
   against 7–11 on A). Under load, the C path and the Python path are the same: a hold longer
   than the Device Buffer empties any ring, as the #409 soak found.
2. **The #409 rounds played at a 20 ms Device Buffer.**
   - **Setting:** `~/.haywire/audio-devices.toml` holds `[devices."System default"]
     buffer_ms = 20`, written 2026-12-06 20:13. That is after #360's tone test that morning,
     which was clean at 100 ms, and around #375's live check *part 2*.
   - **Device:** the #409 studio log names the device as `Device Out 'System default'`, and
     System default is the MacBook Pro Speakers.
   - **Result:** at 20 ms, every commit, v0.6.10 included, runs dry several times a minute
     with no load and about twice a second under studio-like holds. What the owner heard is
     what v0.6.10 does at that buffer.
3. **What did change, from C on: the burst trim (#375).** A and B let a burst after a hold pile
   up until the queue is full: playback then runs about 1 s late (`queue 995 ms`) and drops
   whatever no longer fits. From C on, the queue is trimmed back to the Prefill: latency stays
   at 80–140 ms, and each trim is an audible skip.
   - **Under load:** the trim drops 140–200 k frames a minute at 20 ms, against 97–150 k
     frames on A and B dropped because the queue was full.
   - **With no load:** a trim of about 2,500 frames (50 ms) happens once at the start in
     about half the runs from C on, and never on A or B. That is one skip a run, early on,
     which a listener can hear.
4. **D, C path: one stuck output, not reproduced.**
   - **What happened:** in the first batch with 80 ms holds, one D run on the C path lost the
     device: BlackHole reported "Lost the output device", and the speakers got "being opened
     again" and reached 1100 ms latency. On BlackHole the reopen failed with
     `PortAudioError -9986`, and the 40 ms run then hung until a timeout.
   - **Repeats:** none of 6 repeats on D's C path did it again: 100 ms on both devices, and
     40 ms twice on both.
   - **Status:** worth a look in #409, but it does not explain what the owner heard.
5. **Round 1 of #409 was a real D bug, fixed in `fe53827b1`** (`buffer_frames` counted the
   speakers' latency). Round 2 has no recorded answers (its questionnaire was not submitted).

**Limits.** These runs are headless. The holds only stand in for the studio's load, and the
speakers give counters, not a recording. The listening round below settles what is heard.

## Listening round (pending)

To be planned with the owner: the same tone in this worktree's studio on A, C and D (both paths),
at 100 ms and at 20 ms on System default, the owner marking which sound clean.

## Needs a decision

See the PR body.
