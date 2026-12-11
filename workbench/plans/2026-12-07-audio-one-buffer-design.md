# Audio output: one buffer on the C ring (#323, the owner's option a)

Status: agreed by the owner (2026-12-07, *Decided* below). The evidence comes from a spike on macOS
(`workbench/playground/audio-one-buffer/`); Linux and Windows are not measured yet.

## What the owner asked for

A clean playback engine with as little latency as the machine's load allows, robust when devices
are plugged and unplugged, with feedback precise enough to act on. It should run reliably on
macOS, Linux and Windows, and a patch made on one machine should play on another that has the
devices. The code should be simple and robust.

This design covers the first and third points for output: the latency, the cleanness and the
feedback. Plug and unplug and the other two OSes come after it (*Not in this design*).

## Haywire's restriction, and the bound it sets

Haywire's audio is produced in Python, by the graph's flows, in the process that also runs the
studio. The graph cannot move to a process of its own while the browser shows it (the owner,
2026-12-07). Whatever holds the interpreter in that process (UI work, a collection, an import, a
slow node) delays the producer. During a delay the device can only play audio that is already
queued for it. So **no design can play clean with less audio queued than the longest hold**, and
that queued audio is the latency.

The bound is therefore `latency ≥ longest hold + about one device period and one block`. The
question for any design is how close to that bound it plays clean, and whether it can tell.

## Evidence

The spike (`spike.py`, `sweep.py`, `follow.sh`, `floor_qos.sh`) used one producer for every design
and the same loads:

- **Producer:** a Python thread writes 256-frame blocks of a 440 Hz tone, paced by the clock, as
  the File Player does.
- **Loads:**
  - *holds:* another thread holds the interpreter for exactly 10–150 ms, twice a second;
  - *busy threads:* 4 threads run pure Python all the time.
- **What counts:** a run is clean when its tone, captured from the BlackHole loopback in a second
  process, has no gap. The latency is measured end to end from the same capture: a click on the
  second channel, from its write to its capture.

Three designs share one principle and differ in who plays the device:

- **C ring:** the producer writes straight into haywire-audiocore's ring, and the C callback plays
  it. This is the one buffer this design proposes.
- **Blocking:** PortAudio's blocking stream, as v0.6.5 and the Python path use. PortAudio's own
  callback plays PortAudio's own ring.
- **Python callback:** a sounddevice callback plays a Python queue. The device's thread needs the
  interpreter.

### Lowest real latency that played clean (macOS, BlackHole)

| Load | C ring, 3.12 | Blocking, 3.12 | Python callback, 3.12 | C ring, 3.14t (no GIL) |
|---|---|---|---|---|
| none | 40–50 ms | 43 ms | 40 ms | 30–50 ms |
| holds of 10 ms | 30 ms | 92 ms | **fails**: 36 gaps in 15 s, backlog creeps | 30 ms |
| holds of 30 ms | 41 ms | 97 ms | **fails** | 30 ms |
| holds of 80 ms | 99 ms | 191 ms | **fails** | 30 ms |
| holds of 150 ms | 158 ms | 397–432 ms (204–231 ms not clean) | **fails** | 30 ms |
| 4 busy Python threads | not clean up to 400 ms (one C call per block: 5–14 gaps in 30 s) | 420 ms | **fails** | **14 ms** |

The 3.14t column for blocking and the Python callback is in the sweep's results. Without a GIL
they play clean as well: blocking at 46–96 ms (holds up to 30 ms) and the Python callback at
29–99 ms.

What the table shows:

1. **With the GIL, the C ring plays at the bound:** each hold plus 10–20 ms. The blocking stream
   plays clean too, but only at 2–3× that latency.
   - **Why:** its ring is sized by PortAudio's rules for each host API, in coarse steps of 43, 90,
     205, 397 and 432 ms on this Mac.
   - **What that costs:** the setting does not choose it (#342 had to guess `CORE_AUDIO_SHARE` =
     0.25), and its fill can't be read.
2. **The Python callback fails under every hold, and it does not notice.**
   - **The failure:** its counter stays at 0 while the capture has 36–56 gaps.
   - **Why the backlog grows:** each missed period is a period the device never takes, so the queue
     creeps toward a second of delay. This is how A and B fell 1 s behind.
3. **Today's #409 pipeline is far from the bound.** In the regression check, D's C path with 80 ms
   holds at a 100 ms buffer ran dry 82 times a minute and dropped 120 k frames. The one-buffer C
   ring plays clean at 99 ms under the same load.
   - **The difference:** the queue and the Python thread in front of the ring, and the trim.
   - **Caveat:** the spike's producer is a bare thread, not the graph. That leaves out the
     interpreter's own work per block (about 0.25 ms in the tone graph).
4. **Without a GIL, holds in other threads stop mattering.** On 3.14t the C ring plays clean at
   30 ms under holds of every length, and at 14 ms under 4 busy threads.
5. **With the GIL, CPU-bound Python threads starve the producer, and no design fixes that.** With
   4 busy threads on 3.12, the producer runs up to 2 s late. Each call into C releases the GIL, and
   getting it back costs up to a switch interval per busy thread.
   - **One call per block helps:** cutting the producer's calls into C from four per block to one
     takes it from about 200 gaps to 5–14 in 30 s, but not to clean.
   - **Only two things help fully:** fewer busy threads, or no GIL.
6. **The floor with no load is the OS scheduler, not the GIL.** On both Pythons the producer thread
   sometimes wakes late, now and then by 20–50 ms.
   - **Below 30 ms:** 15–20 ms played clean in only 1–2 of 3 runs of 40 s.
   - **At 30 ms:** clean in 6 of 6 runs in the last batch, but in 1–2 of 2 in earlier ones.
   - **From 40–50 ms:** clean every time.
   - **QoS:** asking macOS for interactive scheduling for the producer thread (QoS *user
     interactive*) changed nothing measurable.
7. **A large ring raises the latency by itself, to the longest hold, at the cost of one dropout.**
   - **Why:** after a hold longer than what is queued, the producer writes the whole hold's audio
     at once, and a ring with room keeps it.
   - **Measured** with the Device Buffer at 10 ms and a 500 ms ring: holds of 30 / 80 / 150 ms
     cost 0–2 gaps, then played clean at 40 / 89 / 172 ms.

### Free-threaded Python (3.14t) today

Haywire does not run without the GIL yet. Two dependencies stand in the way; with stand-ins for
them, a full boot (core, the studio's libraries, audio, NiceGUI) keeps the GIL off:

- `orjson`, which NiceGUI needs, has no free-threaded build at all.
- `samplerate`, haybale-audio's resampler, has not declared that it can run without the GIL, so
  importing it turns the GIL back on.

Not checked: the libraries outside the audio path (OpenCV in haybale-image, torch in
haybale-models).

## The design

The C path becomes the only realtime path on every OS where haywire-audiocore has a wheel.

1. **One buffer per output.**
   - **Writing:** Device Out converts each block to the device's rate and channels and writes it
     straight into the C ring, with one call into C per block. The C callback is the ring's only
     reader.
   - **What goes:** `PullBuffer`'s queue, the burst trim (`MIN_AHEAD_SECONDS`), the
     `OutputLine._feed` thread and its "wait while the device still has some" rule, and
     `asked_latency` with `CORE_AUDIO_SHARE` and `CORE_AUDIO_LEAST_S`. The device's period comes
     from the C counters (`period_frames`).
2. **Latency that follows the load.** The Device Buffer becomes the least latency (the target),
   and the ring is made large, up to a ceiling (500 ms, say).
   - **Rising:** after a hold longer than what is queued, the ring keeps the backlog, so the
     latency rises by itself to the hold. That costs one dropout, not one per hold (finding 7).
   - **Falling:** a slow rate controller on the ring's fill, the drift controller pointed at the
     ring rather than at a Python queue, brings the latency back down to the target. It steers by
     at most about 0.1 %, which nobody hears (1 ms a second).
   - **The same controller:** it also absorbs the drift between the producer's clock and the
     device's.
3. **Feedback in numbers, with the cause.** From what the engine measures:
   - **The latency now:** the ring's fill plus the device's own latency.
   - **The longest delay of the producer:** the time between writes.
   - **Whether the interpreter was held:** a 1 ms ticker thread, as the soak's `GilWatch` does,
     tells a hold of the whole process apart from a slow graph.

   Device Out's status then says, for example: "latency 88 ms (least 30): raised at 12:03:10 after
   the program was busy for 80 ms; back to 30 ms within a minute if it doesn't happen again".
   When a hold exceeds the ceiling, it names the ceiling and what held the program. The dropout
   badge (#349) keeps its states and gets these numbers.
4. **The input as it is.** The C ring of slice 2 records into a 2 s ring, which already holds
   every hold but an import of torch.
5. **The fallback where haywire-audiocore has no wheel:** PortAudio's blocking streams. They are
   GIL-free inside, just coarse (finding 1). The Python callbacks and the `python_callbacks`
   setting go, since they fail under every hold and hide it (finding 2).
6. **Fewer GIL hand-offs on the realtime path:** one call into C per block, and counters read by
   the status's timer, not per block (finding 5).

## Decided (the owner, 2026-12-07)

1. **Several Device Outs on one device: a ring per Device Out, summed in the C callback.**
   Several Device Outs on one device, in one graph or in several, still play their sum, as today.
   - **Today:** `OutputLine.render` sums the users in Python, on the feeding thread this design
     removes.
   - **In C:** `rt_pa_output_callback` (haywire-audiocore, `csrc/rt_stream.c`) reads one ring now.
     A mixing output reads each Device Out's ring and adds it in, which is a new ABI version (2).
   - **Each Device Out keeps its own:** ring, least latency and counters. A ring that runs dry adds
     silence while the others play on, and the dropout is counted on its own Device Out. A latency
     raised by a hold raises only that Device Out's.
   - **Unchanged:** the sum can clip, as today. The JACK output's callback sums in the same way.
   - **What C needs:** a Device Out joining or leaving while the device plays takes a slot in a
     fixed table. A slot is freed only after the callback has stopped reading it.
   - **Not measured yet.** The first step's tests and the regression harness check it: two Device
     Outs with two tones on one device, both in the capture.
2. **Free-threaded Python: tracked** in #427. It lists the blockers (`orjson` through NiceGUI, and
   `samplerate`), and the soak harness gets a check on 3.14t. The design does not wait for it.
3. **A graph headless in a dedicated process:** its own design later, #428.
4. **This design and its spike** go to PR #415 as the record, merged without the listening round:
   the plan of work ends in its own live check. The implementation starts as a new task from
   master.
5. **#409 closes.** The new task takes `RtOutput`, its ring sizing and its tests from #409's
   branch.
6. **System default's Device Buffer stays at 20 ms** until the new engine lands.

## Decided (the owner, 2026-12-08): step 2's open choices

Step 2 (#433) took six choices the design did not spell out; the owner settled them, and one more.

1. **JACK output stays in Python** for step 2. Its callback moves to C with the Linux work: #434.
2. **The fallback stays**, and haywire-audiocore gets wheels for musl Linux, Windows on ARM and
   32-bit ARM (haywire-audiocore#5). The fallback goes once a real Raspberry Pi has played the
   tone test.
3. **One latency setting.** Device Out's Prefill and the Device Buffer merge into one setting, the
   ring's target: step 3, with point 2. Saved graphs then play about one Prefill earlier; the
   compatibility breaks once.
4. **`stalls`** stays a fixed rule: 2 watch looks (0.2 s) that find the ring empty with nothing
   written.
5. **No fade to silence** on a dry ring: the C mixer plays zeros. A dry ring is a dropout, which the
   status already reports. The fade-in on every start stays.
6. **The output meters show the sum.** The C callback keeps each channel's peak of the sum it plays;
   one reader per device reads it while a meter is drawn (haywire-audiocore#6). Until then, the
   meters show the loudest single Device Out as it is written.
7. **The latency changes while it plays** (new). A change of the latency setting applies at once,
   with one dropout, in the large ring of point 2: step 3. The rate controller's slow glide stays
   for the latency the load raised.

## Decided (the owner, 2026-12-08): step 3's choices

1. **The one setting lives on the device**, in Audio devices, where the Device Buffer was:
   Device Out's Prefill goes. Each Device Out on the device starts at it, and each one's latency
   rises and falls on its own. A change in Audio devices applies at once to every Device Out
   playing on the device (one dropout each).
2. **Its name is "Minimum latency (ms)"**, and the status says `latency 88 ms (minimum 30)`. The
   minimum shown counts the floor (a device period and 20 ms) and the device's own latency, so
   it can be above the setting. `audio-devices.toml` keeps the key `buffer_ms`.
   **Changed by #444** (the owner, 2026-12-08): the setting is the total latency heard at least.
   The ring's target is the setting less the device's own latency, and never less than one
   period, so a setting of 80 shows `minimum 80`; where the device's latency and a period take
   more, the status says so.
3. **The default is 50 ms**, for System default and every device with no value saved; saved
   values stay and now mean the minimum.

Step 3 also measured three things the design did not say (`DeviceOutput`, and the regression
check's section G):

- **A ring raised to exactly the hold ran dry at the next hold.** After a dropout the writer puts
  the floor's silence in front of the catch-up (it joins the dropout's own), and the rate
  controller holds the ring at the producer's longest delay of the last 30 s and the floor
  before it glides back. "Back within a minute if it doesn't happen again" is then 30 s and the
  glide.
- **The flow's catch-up of its own start** (the device took about 100 ms to open) raised the
  latency before anything played: within the first second after playback starts, what would
  raise the fill above the minimum is skipped.
- **The drift controller wound up on the glide** (it undershot the target by 7 ms). The rate
  controller is a PI controller in seconds with a time constant of 20 s and a weak integral
  that learns only while the trim is below its limit: it lands within half a millisecond.

## Decided (the owner, 2026-12-09): how far and how fast (#446)

Loading the webcam graph's models held the program for 1.3 to 1.9 s at a time. The latency rose
to the 500 ms ceiling, and the status said nine minutes back. The owner read about 1000 ms:
two rings in a row, Mic → Device Out on BlackHole → Device In → Device Out on the speakers, each
at its ceiling. Two faults came to light:

- **A: the rate controller aimed above the ring.** After a hold longer than the ring, it held
  the fill at the whole hold (2 s), so for 30 s it steered more into a full ring, which refused
  it in small skips (736 frames in 10 s, measured). The held target now stops a floor below the
  ceiling.
- **B: the ceiling never fell.** A ring made larger for a Minimum latency of 900 ms kept its size
  and its ceiling once the minimum was lowered. The ceiling now comes from the least latency and
  the Buffer growth alone.

The choices:

1. **Latency and buffer are two words.** The latency is what you hear, measured: what the buffer
   holds and the device's own latency. The buffer is the tank, Device Out's ring. The Minimum
   latency keeps its #444 meaning and its name.
2. **Buffer growth (ms)**, 500 by default, from 0 to 2000: how far the buffer may grow above the
   minimum. 0: it never grows, and a catch-up refills the ring to the minimum alone. The writer
   skips what would grow it further.
3. **Buffer drain (ms/s)**, 5 by default, from 0 to 20 (2 % faster, a third of a semitone). It eases
   in and out at 0.2 % a second, so the pitch never jumps. At 0 the grown part is cut at once, once
   the Drain delay is over: one dropout, no button.
4. **Drain delay (s)**, 30 by default, from 0 to 300: Audio's alone.
5. **Where they are set:** growth and drain are Audio settings, and each Device Out can set its own
   (`shadow()`). The Minimum latency stays on the device: it is what the device needs, while the
   growth and the drain are what the listener accepts.
6. **The numbers go to the log, not the node.** A node's status is one word, written only when the
   state changes; its badge names the cause and what to change. The log names the node and the
   device: dropouts as warnings, the buffer growing and draining as info, the numbers every 5 s as
   debug, at haybale-audio's log level (Properties, Debug, Log Levels). The Audio Devices editor's
   fold-out keeps the meters, the format and the dropouts.
7. **The Audio Mixer's own input buffer**, which may grow with a hold too, gets its own issue (#452).
8. **The log relates each dropout to the buffer:** a warning per dropout (at most one a second)
   with the silence played, the hold and what the buffer held; a summary when they end, with
   the Minimum latency or Buffer growth that would have played them clean; at debug, how much the
   buffer has to spare over the longest recent hold. No setting for how fast the buffer grows: it
   grows by the hold, at once; growing slower would only drop part of each catch-up.
9. **The hold ticker sleeps 5 ms** (0.3 % of a core while a Device Out plays; 1 ms cost 0.9 %).
   The device watch stays at 100 ms, its reasons written beside `WATCH_SECONDS`.

## Not in this design

- **Plug and unplug.** On macOS and Windows, PortAudio sees a new device only after a restart that
  closes every stream. A spike of a device layer built on miniaudio, inside haywire-audiocore, is
  the owner's option b.
- **Linux and Windows.** The spike and the tone test have to run there, with a loopback device
  (a PipeWire null sink, VB-Cable), before this design is called cross-platform.
- **The input's 2 s ring and a torch import.** That is a separate question.

## Plan of work

1. haywire-audiocore: the mixing output (ABI 2, *Decided* 1), with its C tests.
2. Replace the output's path with the one buffer (points 1, 5 and 6), behind the C library, with
   its tests. Measure it with the regression harness (`workbench/playground/audio-regression/`)
   against v0.6.5 at equal real buffers. The bar is the spike's C ring row.
3. Latency that follows the load (point 2), and its feedback (point 3), with one latency setting
   that changes while it plays (*Decided (2026-12-08)* 3 and 7). **Done** (2026-12-08,
   `feat/audio-latency-follows-load`; *Decided (2026-12-08): step 3's choices*).
4. Live check: the tone test in the studio on the MacBook speakers, with the owner. **Done**
   (2026-12-10; *Live check (2026-12-10)*).

## Live check (2026-12-10)

Studio on master `96c674f07`, macOS, MacBook Pro Speakers. Graph: two File Players → Audio Mixer
(Audio Clock) → Device Out on System default. Load: a 512-node graph, then a webcam graph that
loads its models.

1. **Plays clean:** ok.
2. **Under load:** holds of 1.4–1.7 s (the webcam graph's model load holds the interpreter) drop
   out and do not grow the buffer, by design: the Audio Clock skips its backlog after 0.5 s, and
   1.6 s is beyond Buffer growth's 500 ms. They need the model load out of the audio process:
   #428 or #427. Short holds grow the buffer by the hold (11 → 22 ms, up to 212 ms).
3. **Buffer growth 0:** dropouts, no growth: ok.
4. **Minimum latency 80 ms:** the node plays 81 ms: ok.

Findings, in [#452](https://github.com/going-haywire/haywire/issues/452#issuecomment-7601383222):
dropouts while the buffer held more than the hold, after Audio Mixer waits; a log line that names
the wrong cause and "It grew to 0[ms]".
