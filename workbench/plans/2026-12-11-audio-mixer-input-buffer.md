# Audio Mixer: its input buffer after a hold (#452)

Status: measured, waiting for the owner's decisions (*Decisions* below). Branch
`fix/audio-mixer-buffer`. Findings 1 and 2 of the live check
([#452 comment](https://github.com/going-haywire/haywire/issues/452#issuecomment-7601383222)) are
explained and fixed on the branch. The mixer's own buffer is not changed until the owner decides.

## How it was measured

`workbench/playground/audio-mixer-hold/probe_test.py` builds the graph of the live check in
simulated time: a source (Device In, or a File Player) → Audio Mixer, ticked by an Audio Clock →
Device Out. The Audio Mixer node, its `PullBuffer` inputs, `DeviceOutput`, `DeviceInput`,
`PlaybackLog` and the Audio Clock's `BlockPump` are the real ones. The devices are the tests' fakes.
A hold freezes everything but the two devices, as when the program holds the interpreter.

After a hold, the clock's catch-up ticks and the source's catch-up blocks race on their own threads
in the studio. The probe measures both orders, *sources first* and *clock first*. The source plays
a ramp, so each frame played says when it was recorded: that is the end-to-end latency. Device Out
asks for 50 ms (its ring 43 ms here), and the mixer's Prefill is its default of 8 blocks (43 ms).

## Step 1: a hold of 1 s

| Source | The mixer's input queue | End to end |
|---|---|---|
| File Player | 37 ms before, 38 ms after: it skips its backlog as the clock does | 86 ms, then 70–97 ms |
| Device In | 37 ms before, **995 ms** after (its 1 s queue full, 34 ms dropped); 988 ms at 10 s, 878 ms at 2 min | 86 ms before, **1027 ms** after; 931 ms at 2 min |

- **It grows.** After a hold over 0.5 s, the Audio Clock skips its backlog (`RESYNC_AFTER`). A
  Device In still delivers everything its 2 s ring kept, so the mixer's input keeps the whole hold,
  up to its 1 s queue.
- **It stays for about 16 minutes.** Only the drift controller brings it back, at 1 ms a second.
- **Nothing says so.** Device Out logs "It did not grow: the graph skipped what it owed", which is
  true of its own ring, while the listener hears a second more latency. The mixer logs only the wait.
  Neither Device Out's Buffer growth nor any other setting limits it.
- **Either order:** the same.

## Finding 1: dropouts after mixer waits, while the buffer "held more than the hold"

Both halves of the brief's question have answers:

- **Device Out's ring held what the log said, but not when the log said.** Each dropout did follow
  the mixer's wait, which was longer than the ring held then. Device Out writes the dropout's line a
  second later (`SETTLE_S`), so that the growth it reports is measured. Until now the line named the
  producer's *last* delay, and in that second a short delay over two blocks (10.7 ms), the
  catch-up's jitter, had taken its place. "Buffer held" was then what the grown ring held before
  that short delay.
  - **Reproduced:** with the ring at 43 ms, a wait of 88 ms and a delay of 12 ms after it gave "37[ms]
    of silence: no delivery for 12[ms]; buffer held 105[ms]. The hold was shorter than the buffer".
    That is the live check's line, with this ring's numbers.
  - **Fixed on the branch:** the line names the delay the dropout followed. Now: "no delivery for
    88[ms]; buffer held 43[ms]. It grew to 105[ms]".
- **What the mixer holds back after a wait: nothing.** But when the clock's catch-up ticks come
  first, it loses audio:
  - **What happens:** the input runs dry after its prefill (43 ms). The mixer mixes silence for the
    rest of the wait, starts its input again, and drops the source's catch-up beyond the prefill.
  - **How much:** waits of 58 / 88 / 213 ms mixed 11 / 43 / 165 ms of silence, besides Device Out's
    own dropout.
  - **It comes back with every wait:** after a second wait of 88 ms, Device Out's grown ring (105 ms)
    played clean, and the mixer mixed 43 ms of silence again. Its Prefill does not follow the load.
  - **Nothing logs it:** the mixer's status counts it among its "stalls".
  - *Sources first* loses nothing.

## Finding 2: "no delivery for 11[ms] … It grew to 0[ms]" after 1684 ms of silence

The same cause. After the mixer's 1741 ms wait, a delay of 11 ms came before the line was written
and took the hold's place. 11 ms is under 0.5 s, so the line took it for a catch-up that came, and
said "It grew to" what the ring held.

- **The fix:** `DeviceOutput.last_delay` is now the delay the last dropout followed. At the look
  that counts a dropout, it is the longest of the delays noted since the look before and the one
  still going on, which the next write notes.
  - **Why the delay still going on:** after a hold of the whole program the watch may look first,
    and a graph that delivers late is found dry while it waits.
  - **What it ignores:** a later delay, the catch-up's jitter, does not replace it.
- **The line now:** after a hold over 0.5 s it names that hold and says "It did not grow: the graph
  skipped what it owed".
- **The tests:** `tests/audio/test_latency.py`, one per path:
  - `test_a_dropouts_line_names_the_hold_it_followed_not_a_delay_after_its_catch_up`
  - `test_a_dropout_after_a_hold_the_clock_skipped_names_that_hold_and_no_growth`

## Decisions

1. **After a hold the clock skips (over 0.5 s), with a source that keeps its backlog (Device In,
   a stream).** Today the input keeps up to 1 s and plays it that late for about 16 minutes.
   - a. **Skip it.** Once the ticks come at their pace again after a wait over `RESYNC_AFTER`, each
     input keeps only its prefill. The part dropped is counted and logged, naming the mixer and the
     input. No setting.
   - b. **Device Out's rules.** It grows up to the Buffer growth and drains at the Buffer drain after
     the Drain delay.
   - c. **As it is.**

   **Recommended: a.** The clock skipped, so Device Out drops out and does not grow. Keeping the
   input's backlog only makes everything a hold late, for minutes. The next hold over 0.5 s drops
   out at Device Out anyway, so a grown input buys nothing that can be heard. With a Device In as the
   tick, which catches up rather than skipping, the ticks come back to back. Nothing is skipped then.

2. **After a shorter wait, when the clock's catch-up reaches the mixer before the source's.** Which
   one comes first is up to the threads. Today the input runs dry after its prefill, mixes silence
   for the rest of the wait and drops the source's late catch-up. It does so at every wait longer
   than the Prefill.
   - a. **The input follows the load, as Device Out's ring does.**
     - **Rising:** an input that ran dry keeps its source's catch-up instead of dropping it, so it
       grows by the wait, up to the Buffer growth. Waits as long then play clean.
     - **Falling:** it drains back to its prefill at the Buffer drain, once the Drain delay passed
       without a wait as long.
     - **The log:** its dropouts and its growth, with numbers, as Device Out's.
   - b. **Log it only.** The log names the mixer's dropout, the wait, the silence and the Prefill that
     would have played it clean. The user raises the Prefill, which adds that latency to every
     graph's every moment.
   - c. **A larger default Prefill.** More latency for every graph, and a longer wait still drops
     out.

   **Recommended: a.** It is the owner's rule for Device Out: the latency follows the load, one
   dropout and no more. With b and c, a wait as long drops out again and again. The cost: the
   latency rises by the wait twice, once in the mixer and once in Device Out. Both had to cover it,
   since the source's catch-up came after the clock's.

3. **Where the mixer's growth, drain and drain delay come from** (only with 2 a).
   - a. **Audio settings' Buffer growth, Buffer drain and Drain delay**, for every mixer. No new
     setting.
   - b. **The same, and each mixer can set its own** (`shadow()`, as Device Out's). That is two new
     settings on the node.

   **Recommended: a.** No new setting until a graph needs a mixer that differs from its Device Out.

4. **The mixer's status.** Today it is a line of numbers rewritten every 0.5 s ("1 of 1 inputs
   playing, stalls 0, dropped 0, longest wait for a tick 58 ms"). Since #446 a node's status is one
   word, and the numbers go to the log.
   - a. **One word now**, with the fix (`Playing`, `Dropouts`, `Idle`). The numbers go to the
     haybale-audio log.
   - b. **A follow-up issue.**

   **Recommended: a.** The fix writes the mixer's numbers to the log anyway, so the status can stop
   carrying them.

Recommended: 1 a · 2 a · 3 a · 4 a

## After the decisions

- **The fix and its tests:** the probe's cases as tests at the mixer's seam, with the hold of 1 s
  and a Device In, and a second wait as long with the clock first. Then the node's docs and
  `docs/haybale/audio/audio-arch.md` (its invariant "Live output has one buffer").
- **A live check:** it changes what is heard, so the tone test graph
  (`/Volumes/Ddrive/06_open_tracking_tool/haywire/assets/audio/live-check-tone.haywire`) on the MacBook speakers, under the same load as on
  2026-12-10.
