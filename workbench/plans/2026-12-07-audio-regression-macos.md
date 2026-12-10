# Audio regression check on macOS (#323, before slice 3 goes on)

Status: done (headless: A–E and a bisect between E and A); the listening round was dropped
(*Decided* at the end). F, the one buffer (#323 step 2), and G, the latency that follows the load
(#323 step 3), were added on 2026-12-08.

**Verdict.** Two changes made Device Out on macOS worse, both measured headless:

1. **#375 (`cecd27d18`, C), the burst trim.** It drops Device Out's backlog after every hold of
   the interpreter, even when the device still holds plenty. Raising the Device Buffer, the remedy
   the status gives, no longer helps. At a 450 ms Device Buffer with 80 ms holds, A and B play
   clean, while C and D skip 60–80 times a minute. With the trim off in the test process, C and D
   are clean again.
2. **#342 (`24f7e098b`, in v0.6.10), the Device Buffer's meaning.** On macOS the same value now
   gives about a quarter of the buffer it gave before: 100 ms played as 441 ms on v0.6.5 and as
   110 ms since. At equal real buffers, v0.6.10 is as clean as v0.6.5. The change is deliberate,
   but every saved value now rides out a quarter of the holds it used to.

On top of both, the #409 rounds played on System default at a 20 ms Device Buffer
(`~/.haywire/audio-devices.toml`, set 2026-12-06 20:13). That is about 39 ms on the speakers,
where every commit since v0.6.10 drops out under load.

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
| E | `bb3accd99` v0.6.5 | the engine before Lines (#317), the device manager (#302/#304), revive (#332), #342, pooled callback delivery (#283) |

## How it was measured

The #360 tone test was run headless on each commit (the test is described in the
[#360 comment](https://github.com/going-haywire/haywire/pull/360#issuecomment-7455033394)). It uses the #409
live-check graph, built in code so that every commit gets it in its own format: Begin Play →
File Player (440 Hz, looped, 48 kHz stereo) → Audio Event → Device Out.

- **Run.** The soak environment (`make_env.sh 3.12`, rebuilt after each checkout) runs the
  graph with the Interpreter, as `soak.py` does. Each run lasts 60 s after a 3 s warm-up, and
  Device Out's counters are read once a second.
- **Device Buffer.** It is set per run, the way `soak.py` sets it (`device_out.device_buffer`).
  On E and up to the device manager it is Device Out's own setting `buffer_ms`, set on the node.
  E has no soak harness, so the script carries its own copies of the harness's helpers. From the
  bisect on, each run also records the buffer PortAudio reports for the stream (`device_ms`).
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

## E (v0.6.5) and the bisect

E, measured the same way:

| Device, Device Buffer | no load | 30 ms holds | 80 ms holds |
|---|---|---|---|
| Speakers, 300 ms | 0 / 0 | | |
| Speakers, 100 ms | 0 / 0 | 0 / 0 | 0 / 0 |
| Speakers, 40 ms | 0 / 0 | | 102 / 0 |
| Speakers, 20 ms | 1 / 0 | 6 / 0 | |
| BlackHole, 300 / 100 / 40 / 20 ms | 0 / 0 · 0 gaps each | 0 / 0 · 0 gaps (100, 20) | 0 / 0 · 0 gaps (100, 40) |

E is far cleaner than A at the same setting. Bisect, from E to A (`git log v0.6.5..v0.6.10 --
barn/haybale-audio`), on the configurations that set them apart. Each cell is `late` / dropped_frames,
with the buffer PortAudio reports in brackets:

| Point | Speakers 20 ms, 30 ms holds | BlackHole 20 ms, 30 ms holds | Speakers 100 ms, 80 ms holds | BlackHole 100 ms, 80 ms holds |
|---|---|---|---|---|
| E `bb3accd99` | 9 / 0 (63 ms) | 0 / 0 (105 ms) | 0 / 0 (441 ms) | 0 / 0 (427 ms) |
| before Lines `5a1383c79` | 38 / 0 (63 ms) | 0 / 0 (105 ms) | 0 / 0 (441 ms) | 0 / 0 (427 ms) |
| Lines #317 `8661cec89` | 52 / 0 (63 ms) | 0 / 0 (105 ms) | 0 / 0 (441 ms) | 0 / 0 (427 ms) |
| before #342 `14be9913f` | 51 / 10221 (63 ms) | 0 / 0 (105 ms) | 0 / 0 (441 ms) | 0 / 0 (427 ms) |
| A `0ba4f4b0d` (#342) | 114 / 83577 (39 ms) | 117 / 92272 · 361 gaps (27 ms) | 103 / 12259 (110 ms) | 87 / 38173 · 223 gaps (110 ms) |

The step is #342 (`24f7e098b`, "on macOS Device Out plays about its Device Buffer"). It asks
PortAudio for a share of the Device Buffer (`asked_latency`), so the real buffer shrinks to what
the setting says: 100 ms reports 441 ms before #342 and 110 ms after. On the speakers at 20 ms,
`late` under 30 ms holds also rises from 9 (E) to about 50 before #342 at an unchanged buffer,
somewhere among #283, #302/#304 and Lines. Each of those is one run, so that step is not certain.

### At equal real buffers

A and D at the settings that give E's real buffers (speakers):

| | 30 ms holds, ~60 ms real | 30 ms holds, ~100 ms real | 80 ms holds, ~420 ms real | 80 ms holds, ~444 ms real |
|---|---|---|---|---|
| E | 9 / 0 (63 ms, set 20) | | 0 / 0 (441 ms, set 100) | |
| A | 62 / 0 (set 60) | 0 / 0 (set 100) | 0 / 0 (416 ms, set 300) | 0 / 0 (set 450) |
| D, C path | 0 / 4913 | 0 / 2401 | 9 / 152635 (300 ms) | 7 / 162556 (450 ms) |
| D, Python | 38 / 15196 | 0 / 2444 | 108 / 198443 | 134 / 193147 |

At about 440 ms, A is as clean as E. D is not: on both paths it drops 150–200 k frames a minute.

### The trim (#375)

Speakers and BlackHole at a 450 ms Device Buffer with 80 ms holds:

| | A | B | C | D, C path | D, Python |
|---|---|---|---|---|---|
| Speakers | 0 / 0 | 0 / 0 | 87 / 122134 | 7 / 90297 | 100 / 115163 |
| BlackHole | 0 / 0 · 0 gaps | 0 / 0 · 0 gaps | 14 / 74827 · 62 gaps | 15 / 66982 · 83 gaps | 9 / 92081 · 65 gaps |
| Same, trim off (`--no-trim`: `MIN_AHEAD_SECONDS` = 1e6 in the test process) | | | 0 / 0, 0 / 0 · 0 gaps | 0 / 0, 0 / 0 · 0 gaps | 0 / 0, 0 / 0 · 0 gaps |

The regression starts at C, and the trim alone causes it. The trim drops the queue down to the
Prefill whenever it runs more than max(Prefill, 50 ms) above it
([device.py at C](https://github.com/going-haywire/haywire/blob/cecd27d18/barn/haybale-audio/haybale_audio/io/device.py#L324-L325),
`PullBuffer.write`).
- **What happens after a hold:** the feeding thread, held by the GIL, stops taking from the queue,
  while the File Player's backlog arrives at once. The queue jumps over the limit and is cut,
  although the device's 450 ms buffer would have played straight through. The skip is audible,
  and with the queue emptied the device also runs dry, which counts as `late`.
- **What it was for:** on A and B the same backlog rides on the queue and playback falls behind
  by up to about 1 s at small buffers (the queue table above), which is what the trim was meant
  to stop.

## Findings

1. **#375's burst trim is a regression (C, `cecd27d18`).** At a large Device Buffer it turns
   every hold into a skip, which v0.6.10 rode out. Raising the Device Buffer, the remedy the
   status gives, no longer works. The table above proves it: trim off, clean. It affects C and D
   on both output paths, so it is not slice 3's C output.
2. **#342 changed the scale of the Device Buffer on macOS.**
   - **The scale:** v0.6.5's 100 ms played about 440 ms, and v0.6.10's 100 ms plays about 110 ms.
   - **Equal buffers:** at equal real buffers, v0.6.10 rides out holds as v0.6.5 does: 80 ms
     holds at about 440 ms give 0 / 0 on both.
   - **What it means:** the change is deliberate, so the code is not worse. But a saved setting
     now gives a quarter of the headroom it gave, and the owner's ear compares settings, not
     real buffers.
3. **At small real buffers, A–D drop out alike.** That is the A–D tables at 20–100 ms: no change
   in `late` from A to D, and D's C path counts the fewest with no load.
4. **A smaller step before #342** (E → before Lines, speakers, 63 ms real, 30 ms holds) took
   `late` from 9 to about 50. That is one run per point, and A at 60 ms gives 62. It is real
   enough to note but small next to findings 1 and 2.
5. **The #409 rounds** played at a 20 ms Device Buffer, about 39 ms real on the speakers. That
   is the worst case for findings 2 and 3, and round 1 also hit a D bug (fixed in `fe53827b1`).
6. **D, C path: one stuck output, not reproduced.** In the first batch with 80 ms holds, the
   device was "lost" and reopened, the reopen failed with `PortAudioError -9986`, and the next
   run hung. None of 6 repeats did it again.

**Limits.** These runs are headless. The holds only stand in for the studio's load, and the
speakers give counters, not a recording; on BlackHole the counters and the captured gaps agree.

## F: one buffer on the C ring (#323 step 2, 2026-12-08)

F is `feat/audio-one-buffer` at `27a7e1611`: each Device Out writes into its own ring, and
haywire-audiocore 0.0.2's mixer (ABI 2) plays the sum in the device's callback. It was measured
as above, with three differences:

- **Environment.** It ran in the worktree's own environment (`uv run`), not `make_env.sh`.
- **Prefill.** The node's default Prefill of 8 blocks (43 ms) applies.
- **Real latency.** The real latency is the ring's fill plus PortAudio's latency (5.3 ms),
  read once a second (`latency_ms`). Each cell gives its median and, in brackets, its maximum.

Cells are `late` / dropped_frames over the 60 s; for BlackHole they also give the gaps in the
captured tone. `stalls` stayed 0 in every run.

| Holds, Device Buffer | Speakers | BlackHole |
|---|---|---|
| none, 20 ms | 0 / 0 · 79 ms (107) | 1 / 683 · 4 gaps · 68 ms (94) |
| 30 ms, 20 ms | 2 / 278 · 84 ms (98) | 10 / 1100 · 10 gaps · 66 ms (89) |
| 30 ms, 40 ms | 0 / 0 · 105 ms (115) | 1 / 4421 · 4 gaps, all at 52 s · 84 ms (111) |
| 80 ms, 80 ms | 2 / 241 · 147 ms (153) | 9 / 877 · 9 gaps · 129 ms (150) |
| 80 ms, 120 ms | 0 / 0 · 184 ms (191) | 0 / 0 · 0 gaps · 171 ms (192) |
| 80 ms, 400 ms | 0 / 0 · 467 ms (473) | 0 / 0 · 0 gaps · 449 ms (455) |

The same setups compared with E, A–D and the spike's C ring row:

| | E (v0.6.5) | A–D | Spike, C ring (BlackHole) | F |
|---|---|---|---|---|
| 30 ms holds, about 60 ms real | 9 / 0 (speakers, 63 ms) | A 62 / 0; D, C path 0 / 4913 | clean at 41 ms | 10 late (BlackHole, 66 ms); 2 late (speakers, 84 ms) |
| 30 ms holds, about 100 ms real | not measured | A 0 / 0; D, C path 0 / 2401 | clean | 0 / 0 (speakers, 105 ms); 1 late (BlackHole, 84 ms) |
| 80 ms holds, about 440 ms real | 0 / 0 | A 0 / 0; D 7 / 162556 | clean | 0 / 0 on both |
| 80 ms holds, lowest clean | about 440 ms | about 440 ms (A); none (C, D) | 99 ms | 171–184 ms |

**What F shows:**

1. **The trim's regression is gone.** With 80 ms holds at a Device Buffer of 400 ms, F plays
   clean on both devices, where C and D skipped 60–80 times a minute. Raising the Device Buffer
   helps again.
2. **F is clean at well under half of v0.6.5's latency under 80 ms holds:** 171–184 ms against
   about 440 ms.
3. **F does not reach the spike's bar yet.** The spike played clean at 41 ms (30 ms holds) and
   at 99 ms (80 ms holds); F needs about 105 ms and 171 ms. Three causes were seen:
   - **The default Prefill.** 43 ms of the latency is the Prefill, which the spike did not have.
   - **The drift controller overshoots after the start.** Playback starts with the flow's
     start-up burst in the ring, about 1000 frames above the target. The integral term winds up
     while it drains that excess, and the fill then falls below the target. With no load at
     20 ms (BlackHole), it went from 3988 frames down to 2103, with a target of 3008. Holds then
     find less in the ring than the setting asks. The design's step 3 (a slow controller pointed
     at the ring) replaces this tuning.
   - **The flow's own delays.** With no load, the ring sometimes dropped to 200–650 frames: the
     producer waited 40–50 ms without a hold. This is the OS scheduler floor the spike also
     measured (design, finding 6).
4. **One bias was found and fixed on the way.** The first run of F steered the drift on every
   look of the Line's watch. A look delayed by a hold reads the ring drained, before the flow has
   caught up. Steering on it raised the fill until the ring overflowed: with 80 ms holds at
   400 ms, there were 67 gaps a minute on BlackHole and the fill crept up to the ring's capacity.
   Since `27a7e1611`, a look that comes more than 20 ms late does not steer
   (`LATE_LOOK_SECONDS`). The same setup then plays 0 / 0 with 0 gaps.

## G: latency that follows the load (#323 step 3, 2026-12-08)

G is `feat/audio-latency-follows-load`. The setting is the device's Minimum latency (`--buffer-ms`
sets it, as it set the Device Buffer); Prefill is gone. The ring holds up to 500 ms, a hold
raises the latency with one dropout, and the rate controller holds it at the producer's longest
delay of the last 30 s and the floor (a period and 20 ms) before it glides back. It ran as F did,
in the worktree's own environment.

Cells are `late` / dropped_frames over the 60 s after the warm-up, `late` with the warm-up in
brackets (the first rise usually falls in it), the gaps in BlackHole's capture, and the real
latency's median and maximum. `stalls` stayed 0. "Minimum" is what the status shows: the setting
or the floor, and the device's own latency (BlackHole 5 ms, the speakers 17–23 ms).

| Holds, Minimum latency | Speakers | BlackHole |
|---|---|---|
| none, 20 ms | 0 / 0 (0) · 65 ms (71) · minimum 48 | 0 / 0 (0) · 0 gaps · 106 ms (139) · minimum 31 |
| 30 ms, 20 ms | 0 / 0 (2) · 108 ms (124) | 0 / 0 (0) · 0 gaps · 94 ms (112) |
| 30 ms, 40 ms | 1 / 357 (3) · 108 ms (149) | 0 / 0 (0) · 0 gaps · 162 ms (200) |
| 80 ms, 20 ms | 0 / 0 (1) · 137 ms (153) | 0 / 0 (0) · 0 gaps · 153 ms (174) |
| 80 ms, 80 ms | 1 / 247 (2) · 160 ms (170) | 0 / 0 (0) · 0 gaps · 163 ms (190) |
| 80 ms, 120 ms | 0 / 0 (0) · 159 ms (173) | 0 / 0 (0) · 0 gaps · 164 ms (203) |
| 80 ms, 400 ms | 0 / 0 (0) · 421 ms (426) | 0 / 0 (0) · 0 gaps · 406 ms (410) |
| 150 ms, 20 ms | 2 / 1226 (3) · 272 ms (310) | 2 / 553 (3) · 2 gaps · 262 ms (272) |

Against F and the spike's C ring:

| | F (step 2) | G | Spike, C ring (BlackHole) |
|---|---|---|---|
| 30 ms holds, low setting | 10 late, 10 gaps (BlackHole, 20 ms); 2 late (speakers) | 0 gaps (BlackHole, 94 ms); 0 after the warm-up (speakers, 108 ms) | clean at 41 ms |
| 80 ms holds, low setting | 9 gaps (BlackHole, 80 ms) | 0 late at all (BlackHole, 20 ms setting, 153 ms) | clean at 99 ms |
| 80 ms holds, lowest clean | 171–184 ms | 137–153 ms, from a 20 ms setting | 99 ms |
| 150 ms holds | not measured | 3 dropouts in all, then 262–272 ms | clean at 158 ms |
| no load, 20 ms | 1 late, 4 gaps (BlackHole, 68 ms) | 0 (BlackHole, 106 ms; speakers 65 ms) | 40–50 ms |

**What G shows:**

1. **The setting no longer decides whether it plays clean.** From a 20 ms minimum, 30 and 80 ms
   holds play without a gap on BlackHole, and the latency settles where the holds need it. F
   needed the user to find 120 ms by hand.
2. **One dropout per rise, not one per hold.** The first versions of step 3 rose to exactly the
   hold and ran dry at the next one (3 dropouts in 3 s at 80 ms holds); with the floor's silence in
   front of the catch-up and the 30 s hold, a rise costs 0–3 dropouts per run in all.
3. **Latency above the spike's bar, by the flow's own delays.** G plays 40–60 ms above the spike
   under holds, and at 106 ms with no load on BlackHole, where F played 68 ms with 4 gaps. The
   ring holds the producer's longest delay of the last 30 s, and the graph's producer waits up
   to 60–110 ms now and then even without load (the OS scheduler floor of the design's finding
   6, and the graph's own work, which the spike's bare thread did not have). The floor added on
   top (25 ms) and the 30 s memory are the knobs if this is too much.
4. **150 ms holds** cost 3 dropouts in all, as the hold's length varies: each longer one raises it
   again.

## Decided (the owner, 2026-12-07)

The regression gets no fix of its own. Device Out moves to one buffer on the C ring, which
removes the burst trim together with the queue in front of the ring:
[2026-12-07-audio-one-buffer-design.md](2026-12-07-audio-one-buffer-design.md), *Decided*. The
listening round is dropped, since that design ends in its own live check, and #409 closes.
