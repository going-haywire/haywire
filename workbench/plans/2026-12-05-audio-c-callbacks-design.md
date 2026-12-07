# Realtime audio callbacks in C, without the GIL (haywire#323): design

Date: 2026-12-05 · Branch: `docs/audio-c-callbacks-design` · Issue: [#323](https://github.com/going-haywire/haywire/issues/323) · Evidence: [2026-12-04-audio-soak-results.md](2026-12-04-audio-soak-results.md) · Harness: [workbench/playground/audio-soak/](../playground/audio-soak/README.md)

| Status | design decided (owner, 2026-12-06); no code, no repository, no package yet. Slice 0 done ([#364](https://github.com/going-haywire/haywire/pull/364)) |
|---|---|

## Summary

- **The C callback only copies.** Device buffer → lock-free ring (input), ring → device buffer
  (output), and a few atomic counters. It never takes the GIL, allocates, locks or logs.
- **Python moves one thread out.** `InputLine._on_audio` keeps its signature
  (`InputCallback = (data, overflowed, missed)`), but a reader thread per input stream calls it
  after draining the ring, instead of the device's thread. Output already has this shape:
  `_JackOutput` is a ring with a Python writer, and the C version replaces only its `_process`.
- **Loss stays counted, and gets one more source.** The ADC-gap count of #344 (`AdcGaps`) moves
  into C, and the C ring counts the frames it had no room for when Python held the GIL longer
  than the ring is deep. Both reach Python as `missed`. #343's in-place reopen sits above the
  backend and carries over unchanged.
- **Recommended packaging:** a separate small package, a plain shared library (no Python API,
  no libjack or PortAudio linked) loaded by cffi in ABI mode, one wheel per platform, built with
  cibuildwheel, in a repository of its own. haybale-audio stays pure Python and falls back to
  today's Python callbacks wherever the package is missing or fails to load.
- **Recommended platform order:** PortAudio first (macOS, where the soak measured silent input
  loss of 2–71 % under GIL load), JACK second. The Linux baseline (slice 0, #364) shows JACK on
  PipeWire losing input the same way (9.1 % at 100 ms holds, 50.1 % with 8 busy threads), not
  more, so the order stands; it reverses the issue's "Linux first".
- **The PipeWire config folder stays as long as the Python fallback can run on JACK.** With the C
  callback it is applied only when the fallback is in use; whether it can go entirely is decided
  by a cancel stress run (slice 5).
- **Success is decided by numbers** from the soak's GIL sweep and the loopback clicks: 0 % input
  lost for every hold shorter than the ring, and the counters equal to the measured loss for the
  holds that are longer (see *Measurement plan*).

## What the C callback does

One small C library, `rt` below (package `haywire-audiocore`), with two stream kinds and no
knowledge of Haywire.

### Input

```
device buffer ──(C callback, realtime thread)──▶ SPSC ring ──(reader thread, Python)──▶ InputLine._on_audio
```

At every device period the C callback:

1. copies the period's frames, interleaved float32, into the ring if it has room; frames it has
   no room for are dropped and added to `ring_dropped_frames`;
2. adds `frames` to `frames_delivered` (the liveness count, see below);
3. PortAudio only: computes the ADC gap from `timeInfo->inputBufferAdcTime` exactly as `AdcGaps`
   does today (half a block of tolerance, a clock that went back only resets), and adds it to
   `adc_missed_frames`; adds 1 to `overflows` when `statusFlags & paInputOverflow`;
4. JACK only: reads each port with `jack_port_get_buffer` and interleaves; JACK's xrun callback
   (also C) adds 1 to `overflows`;
5. records its own duration and the gap since the last call into `cb_max_ns` / `cb_gap_max_ns`
   (max since last read, reset by the reader) for the soak.

All counters are 64-bit atomics written by the callback and read by Python
(`atomic_load`/`atomic_fetch_add` with relaxed order; the ring's indices use acquire/release).

The **reader thread** (Python, one per input Line, replacing nothing: today the Line's
`_watch` thread is separate and stays) loops:

- wait `READ_SECONDS` (option R below), then read the counters and drain the ring in
  `LINE_BLOCK` frames (256, as today; the C side does the reblocking JACK's `_process` does now in
  Python, so `_pending` goes from `_JackInput`);
- for each block call `callback(block, overflowed, missed)`, where `overflowed` and `missed` are
  the counter deltas since the last call, given with the first block of the batch.
  `missed = Δadc_missed_frames + Δring_dropped_frames`.

The reader calls into the ring through cffi, which lets go of the GIL during the C call, and the
copy out is one `ffi.memmove` into a numpy array per batch.

### Output

```
Line._feed (Python thread) ──write──▶ SPSC ring ──(C callback)──▶ device buffer
```

The C callback copies `min(frames, available)` from the ring, zero-fills the rest, and sets
`ran_dry` (an atomic flag the next `write` reads and clears, as `_JackOutput._ran_dry` today)
when it fills zeros after something played. `write_available`, `buffer_frames` and `write` keep
the `OutputStream` protocol ([streams.py](../../barn/haybale-audio/haybale_audio/io/streams.py)):
Python-side these read the ring's fill against the asked fill, exactly as
[`_JackOutput.write_available`](../../barn/haybale-audio/haybale_audio/io/jack_system.py) does.
The ring is sized to the Device Buffer (and at least two device periods), with room for
PipeWire's longest period besides, as `_JackOutput` sizes it today.

### Getting at libjack and PortAudio without linking them

The library links neither. Python hands it the function pointers it needs from the libraries
JACK-Client and sounddevice already loaded (`jack._lib`, `sounddevice._lib`, both cffi
libraries), in a struct at stream creation:

- JACK: `jack_port_get_buffer`. Python registers the C process callback with
  `jack._lib.jack_set_process_callback(client._ptr, rt.jack_process, stream)` instead of
  JACK-Client's `set_process_callback`, and the xrun callback the same way. The client, ports,
  activation, links, shutdown and port-connect callbacks stay JACK-Client's (they run on
  PipeWire's main-loop thread, not the data loop; to be confirmed in slice 5, see *PipeWire*).
- PortAudio: Python calls `sounddevice._lib.Pa_OpenStream` itself with `rt.pa_input_callback` /
  `rt.pa_output_callback` and the stream struct as user data, because PortAudio takes the
  callback at open; sounddevice's `InputStream` cannot carry a C callback. Device index,
  `PaStreamParameters`, latency and `PaWasapiStreamInfo` (`_extra_settings`) are built from the
  same values as today. Start, stop, close, `Pa_GetStreamInfo` (latency) go through `sd._lib` too.

This keeps the system's libjack (PipeWire's) the one in use, and one wheel per OS and CPU, with
no Python headers.

### Where the Python side lives

In haybale-audio: one module (working name `io/rt_streams.py`) with the cffi `cdef`, the loader,
and `_RtInput` / `_RtOutput` classes implementing `InputStream` / `OutputStream`. The C package
ships only the binary and a function that returns its path (as soundfile's
`_soundfile_data` does). The library exports `rt_abi_version()`; the loader refuses a library
whose ABI version it does not know and falls back (*Fallback*). So the C package's releases are
rare, and every behaviour change stays in the monorepo.

## How the existing behaviour carries over

| Today | With the C callback |
|---|---|
| `InputCallback` called on the device's thread | called on the reader thread; signature unchanged; `InputLine._on_audio` unchanged except the liveness note below |
| `AdcGaps` in Python (#344) | the same arithmetic in C; `AdcGaps` stays for the fallback; one shared doctest table drives a C unit test and the Python doctest |
| PortAudio `input_overflow`, JACK xrun → `overflowed` | atomic `overflows` counter in C, delta per batch |
| loss nobody counted (GIL holds) | gone while the hold is shorter than the ring; longer holds counted as `ring_dropped_frames` → `missed` |
| `InputLine._audio_at = time.monotonic()` in the callback (liveness, `_watch`) | the reader sets it from `frames_delivered` advancing, not from Python getting a block: a long GIL hold no longer looks like a silent device (the torch import's false *silent* revive, #344 comment) |
| #343: `_open_again` closes and opens the stream in place, `_gap_from` counts the gap | unchanged: it calls `self._backend.open(...)`, which now returns an `_RtInput`; the ring and its counters are per stream, so the new stream starts at 0 and `_gap_from` counts the gap as today |
| #343: `_Retry` tries a failed revive again | unchanged (above the backend) |
| `DeviceInput` queue: `QUEUE_SECONDS = 0.5` | must hold at least the ring's depth, or the burst the reader delivers after a long hold overflows into `lost` (`device.py:332`). Raised to the ring depth in the same slice |
| `_JackOutput` ring with Python `_process` | same ring semantics, C `_process` |
| `_PortAudioOutput`: blocking stream; `asked_latency`, `CORE_AUDIO_SHARE`, `CORE_AUDIO_LEAST_S` (#342) | callback stream with a ring sized to the Device Buffer; the three go once macOS has the C output, and stay for the fallback until then (issue comment) |

## Packaging

### Choice P: what form the C code takes

- **P-a. A separate package, a plain shared library loaded by cffi in ABI mode, no Python API,
  wheels `py3-none-<platform>` via cibuildwheel** (the issue's proposal). One wheel per OS and
  CPU: manylinux x86_64 and aarch64, macOS universal2 (or arm64 and x86_64), Windows amd64.
  No new runtime dependency: cffi already comes with sounddevice and JACK-Client. The build is a
  plain C compile (no Python headers), so cibuildwheel runs one Python per platform and the wheel
  is retagged py3-none.
- **P-b. C inside haybale-audio.** Rejected in the issue: five wheels, a cross-OS job in
  `publish.yml`, a build backend that compiles (hatchling does not), and a C compiler for every
  developer because the workspace installs `barn/*` from source.
- **P-c. cffi API mode (a CPython extension) in a separate package.** One wheel per Python
  version and platform (3.12, 3.13, 3.14 × 5 platforms) for no gain: the library needs no Python
  API.
- **P-d. An existing package.** `rtmixer` (by sounddevice's author) runs a C PortAudio callback
  into PortAudio's ring buffers through cffi, the same idea. It covers PortAudio only (JACK would
  still need ours), is API mode, and its maintenance and wheel coverage would have to be checked
  first. Worth reading for its callback; not worth depending on.
- **P-e. No C: the callbacks in a child process**, writing into shared memory. Isolates the GIL
  without a compiler, but the realtime thread is still Python (the child's own collections and
  the cancel hang remain), Python has no atomics for a lock-free ring, and a second process per
  device brings its own lifecycle and permission questions (macOS microphone access).
- **P-f. Free-threaded Python (3.13t/3.14t).** Removes the GIL wait, not measured, and depends on
  every native dependency (numpy, samplerate, soundfile, torch for speech) shipping free-threaded
  wheels. A later check, not a plan.

**Recommendation: P-a.**

### Choice N: name and home (reserved for the owner)

- **N-a. A new repository in going-haywire** with its own cibuildwheel workflow and PyPI trusted
  publishing, released on its own version line. The monorepo's `publish.yml`, the lockstep
  release and `uv sync` do not change; haybale-audio pins a range of it.
- **N-b. A folder in the monorepo** (`packages/<name>/`) with a workflow of its own on its own tag.
  It must stay out of the uv workspace (or every developer builds it from source, P-b's problem),
  and it adds a second release flow to the monorepo.

**Recommendation: N-a**, because the C code changes rarely and its release must not touch the
monorepo's. Name: not `haybale-*`, which means a Haywire library (glossary); something like
`haywire-rtaudio` or `haywire-audio-rt`.

**Decided (owner, 2026-12-06): N-a, named `haywire-audiocore`.**

### Choice D: how haybale-audio depends on it

- **D-a. A required dependency with platform markers** for exactly the platforms it has wheels
  for (`"haywire-audiocore>=0.1; sys_platform == 'darwin' or (sys_platform == 'linux' and platform_machine in 'x86_64 aarch64')"`).
  Everyone on those platforms gets it without asking; elsewhere the fallback runs.
- **D-b. An extra** (`haybale-audio[rt]`). Users must know to ask; most would not.
- **D-c. Required everywhere, with an sdist.** An unsupported platform then needs a compiler at
  install, the problem the separate package exists to avoid.

**Recommendation: D-a.** No sdist is published; the repository is the source.

## Platform order (reserved for the owner)

The issue proposed Linux first, because the PipeWire cancel hang lives there. The soak changed the
picture: the hang is worked around (`loop.cancel = false`, #317), while silent input loss under
GIL load is measured on macOS (PortAudio) and not yet on Linux at all.

- **O-a. Linux/JACK first** (the issue). The JACK side is the smaller change (the client stays
  JACK-Client's; only the process callback is swapped), and it addresses the hang's root cause.
  But its gain is not measured yet, and the owner's machine, where the soak runs, is a Mac.
- **O-b. PortAudio first, JACK second.** The measured failure is fixed first, on the machine that
  measured it, and the same code covers Windows. The PortAudio side is the larger change (opening
  the stream through `sd._lib` instead of `sd.InputStream`), and it carries the #342 cleanup.
- **O-c. Both in one go.** One release of the C package covering both, but a slice twice the size
  and two platforms to measure at once.

**Decided (owner, 2026-12-05): this choice waits for the Linux baseline** (slice 0): the soak's
GIL sweep on Linux with JACK on PipeWire. It is the evidence for O, and the JACK slice's before.
Slice 0 blocks only this decision and slice 4; slices 1–2 can run beside it.

The rule set before the baseline: if Linux loses input the way macOS does, O-b holds; if the JACK
path loses more, O-a, and slice 4 moves before slices 2–3.

**The baseline (slice 0, 2026-12-05, [#364](https://github.com/going-haywire/haywire/pull/364);
[results](2026-12-04-audio-soak-results.md#linux-jack-on-pipewire-323-slice-0)): Linux loses input
the same way, by the held time, with its counters at 0.** It loses less at short holds (20 ms:
0.0 against 2.1 %, below one 21.3 ms JACK period), about the same at 50–100 ms, and more under
long holds and collections (500 ms: 22.7 against 19.6 %; gc 10 M: 40.6 against 28.3 %). Its
output does not drop out under holds (`late` 0: the JACK output already plays from a ring a
callback reads), where macOS's does.

One caveat to the comparison: the Linux figures count input at `InputLine._on_audio`, the macOS
tables at PortAudio's callback. The two agree at rest and at 100 ms holds, but not at 8 busy
threads: counted at the Line, macOS lost 35.5 %, not 70.6 %, so Linux's 50.1 % is *more* there.

**Recommendation: O-b stands.** The two lose input on the same mechanism and by similar
amounts: a little more on Linux under heavy load, a little less under light load. That is not
the "JACK loses more" the rule meant. macOS still gains on both sides (the input, and the output
dropouts and #342's latency that Linux does not have), and its harness and machine are at hand.
The JACK slice has its before now, so it can follow without a further measurement.

**Decided (owner, 2026-12-06): O-b**, PortAudio first, JACK second.

Windows: same code as macOS (PortAudio), so it costs a wheel and a test run, not a slice. Its
wheel is in the C package's matrix from its first release (option W-a in slice 1) or later.

## Fallback to the Python callbacks

The Python callbacks stay, as they are, wherever the C path does not run.

- **F-a. Automatic only.** `rt_streams` tries to import the package and load the library; on
  `ImportError`, `OSError`, or an unknown ABI version, the backends use today's classes, and the
  library logs once at INFO which path it runs. A failure to open an `_RtInput`/`_RtOutput`
  (a PortAudio error) is a Refusal as today, not a fallback: the device would fail the same way.
- **F-b. Automatic, plus a switch to force Python callbacks**, for the soak's before/after on one
  install and for a user who meets a C-path bug. As a field on `AudioSettings`
  ([audio_settings.py](../../barn/haybale-audio/haybale_audio/settings/audio_settings.py), the
  existing LibrarySettings), read when a Line opens.
- **F-c. Automatic, plus an environment variable.** No precedent in haybale-audio for a behaviour
  switch by environment; the settings exist for this.

**Recommendation: F-b.** The Device In / Device Out status shows which path a Line runs
(*C callback* / *Python callback*), so a report says which one it was.

## PipeWire config folder

`pipewire_config.use_own_config()` exists because a Python process callback can be cancelled
while it waits for the GIL ([insight](../../.insights/project_pipewire_jack_cancel_hang.md)). With
the C callback no Python runs on `data-loop.0`, if the other JACK callbacks do not run there
either: xrun (moved to C here), buffer size (moved to C here: the C stream recomputes its fill),
shutdown, port connect and port registration (JackWatch). Whether pipewire-jack calls any of the
last three on the data loop is to be read in `pipewire-jack.c` (1.6.9) in slice 5.

- **C-a. Keep the folder always.** Belt and braces; costs nothing at run time, but keeps the
  folder of links and `PIPEWIRE_CONFIG_DIR` for every user.
- **C-b. Apply it only when a JACK stream would use the Python fallback.** `PIPEWIRE_CONFIG_DIR`
  is read when the first client opens, so the decision is made once, before it, from whether
  the C library loaded (and the F-b switch).
- **C-c. Remove it** once the cancel stress passes without it on the C path.

**Recommendation: C-b in slice 5, and C-c only if the fallback is ever removed.** The cancel stress
(the #317 start/stop cycles, which hung within 4–65 cycles without the setting) must pass 500
cycles on the C path with the folder off, before C-b ships.

## Further choices

**R. How the reader thread waits.**
- R-a. Polls: sleeps `READ_SECONDS` (half a Line block, ~2.7 ms at 48 kHz), drains whatever is
  there. Simple; adds up to one interval of latency.
- R-b. Waits on a semaphore the C callback posts (POSIX `sem_post` on Linux, a dispatch
  semaphore on macOS, an event on Windows), through a C call that releases the GIL. Lower latency,
  three platform paths in the C library.

**Recommendation: R-a**, measured in slice 2 (the latency column); R-b only if the interval shows.

**K. How deep the input ring is.**
- K-a. A fixed 2 s. Covers every hold in the soak but the torch import (5.4 s): gc of 10 M objects
  held 1.07 s at most. 2 s of 64 channels at 48 kHz is 24.6 MB; of 2 channels 0.8 MB.
- K-b. Seconds per channel count (e.g. 2 s up to 16 channels, 0.5 s above).
- K-c. A field on `AudioSettings`.

**Recommendation: K-a** as a constant, revisited with the soak's numbers. A hold longer than the
ring still loses audio, now counted.

**X. A duplex stream per device** (issue comment, from #342 and #343). On macOS, Core Audio shares
one buffer size per device across both directions; a second stream asking another stops the
input (AUHAL -50). A C callback does not change this.
- X-a. Keep two streams and #343's in-place reopen (~0.5 s of missed input above a 40 ms Device
  Buffer, now counted).
- X-b. One duplex PortAudio stream for a device both a Device In and a Device Out use, opened by
  whichever comes first and reopened as duplex when the other arrives. Couples the two Lines (one
  block size, one latency, opened and closed together) in `Lines`.
- X-c. Decide after slice 3, with the soak's one-device runs on the C path.

**Recommendation: X-c.** It is a `Lines` design change beside #323, not part of the copy-only
callback; slice 3's numbers say whether the reopen's cost still matters.

## Measurement plan

The soak harness measures everything, with two changes (slice 2): `CallbackProbe` cannot wrap a
C callback, so on the C path the probe reads the C counters (`frames_delivered`,
`ring_dropped_frames`, `adc_missed_frames`, `overflows`, `cb_max_ns`, `cb_gap_max_ns`, the ring's
high-water mark) once a second; and `in_short_pct` is computed from what reached
`InputLine._on_audio` (a Line-level count), against 48 kHz, on both paths, so before and after
use the same definition. The loopback's clicks are the independent check: a click lost is audio
lost, whatever any counter says.

Every row runs on both paths on one install (switch F-b): **before** = Python callback, **after** =
C callback. Two devices (BlackHole 16ch in, MacBook speakers out, Device Buffer 20 ms) unless noted.

| Run | Before (2026-12-04 results) | After: success when |
|---|---|---|
| GIL holds 5 / 20 / 50 / 100 / 200 / 500 ms | input lost 0.4 / 2.1 / 5.2 / 10.1 / 11.2 / 19.6 %, counters 0 | input lost ≤ 0.1 % in every row, all clicks back; `missed` = 0 |
| `gc.collect()` 2 M / 10 M objects | 10.1 / 28.3 % lost | ≤ 0.1 %, clicks back |
| 8 busy Python threads | 70.6 % lost, `late` 597/min | ≤ 0.1 % lost; `late` ≤ 5/min |
| torch import (5.4 s hold) | false *silent* revive, 202 blocks dropped | no *silent* revive; the loss beyond 2 s counted: `missed` within one block of the measured shortfall |
| Output `late` at 20 ms Device Buffer, holds 20–100 ms | 17–102/min | 0/min for holds below the output ring's fill (expected: the C output keeps playing what it holds) |
| End-to-end latency, 20 ms Device Buffer (loopback) | 156 ms p50 | not worse; expected well below once the C output plays the Device Buffer (#342); recorded, not a pass/fail |
| Best clean (b64, Prefill 4, 5 ms) | 35.5 ms | not worse |
| Hour at rest, 3.12 and 3.13 | 0 lost/overflow/stall, `late` 1–16/h | the same; RSS flat |
| Churn 50 cycles × 2, edits | no hang, stop ≤ 1.1 s | the same |
| One device both ways (#343) | input gap ~3 s per start, reopen | the same or better; every missed frame counted (X-c reads this) |
| C callback cost | Python 60–70 µs p50, 280–430 µs p99 | `cb_max_ns` ≤ 50 µs at 64 channels, under every load |
| Linux, JACK on PipeWire: the GIL sweep (slice 0, counted at the Line) | holds 20 / 50 / 100 / 200 / 500 ms: 0.0 / 3.4 / 9.1 / 14.5 / 22.7 % lost; gc 2 M / 10 M: 14.0 / 40.6 %; 8 busy threads 50.1 %; `late` 0 under holds; counters 0 | as the macOS rows |
| Linux, hour at rest (slice 0) | 3601 / 3601 clicks, 0 lost / overflow / stalls / late, 100 ms p50 | the same |
| Linux: cancel stress, folder off | hang within 4–65 cycles (#317) | 500 cycles, no hang |

#323 counts as done when the macOS GIL rows and the Linux rows meet the *after* column. If the
GIL rows do not improve, the design is wrong where it is assumed right (that the callback was the
only thing waiting for the GIL), and slice 3 onward waits.

## Slices

Each slice is one PR. Slice 1 lands in the new repository (N-a); the others in the monorepo.
The C package's publish (slice 1) and the haybale-audio dependency (slice 2) are the owner's to
approve.

| # | Slice | Where | Done when |
|---|---|---|---|
| 0 | **Linux baseline**, before decision O and slice 4, beside slices 1–2 (owner, 2026-12-05). A task of the lead on the Mac (`test/audio-soak-linux`) teaches the harness JACK: `CallbackProbe` times `_JackInput._process` (today it wraps only `sounddevice.InputStream`, so on JACK the callback columns and `in_short_pct` stay empty), `in_short_pct` counts what reaches `InputLine._on_audio` on both paths, and one script sets up a PipeWire null sink and runs the GIL sweep and an hour at rest unattended. The owner runs it on the Linux machine (no agent there) and pushes the result files; the task writes them into the soak results. | monorepo, `workbench/` | the Linux row of the *before* column is filled. **Done 2026-12-05** ([#364](https://github.com/going-haywire/haywire/pull/364)) |
| 1 | **The C package.** SPSC ring, counters, PortAudio and JACK callbacks (both: the C is small, and one ABI saves a second release), `rt_abi_version`; C unit tests (ring, ADC gaps from the shared table, a fake device driving the callbacks); cibuildwheel for macOS and manylinux (W-a: Windows too, W-b: later). Released as 0.1.0. | new repository | wheels on PyPI for the chosen platforms |
| 2 | **PortAudio input in C.** `rt_streams` loader and `_RtInput`; `PortAudioInputBackend.open` returns it when the library loaded; the F-b switch and the status line; reader thread; liveness from `frames_delivered`; `DeviceInput` queue raised to the ring depth; soak probe reads the counters. | haybale-audio, harness | the macOS GIL rows meet *after* |
| 3 | **PortAudio output in C.** `_RtOutput` with a ring sized to the Device Buffer; `asked_latency`, `CORE_AUDIO_SHARE`, `CORE_AUDIO_LEAST_S` used only by the fallback; one-device runs for X-c. | haybale-audio | output `late` and latency rows recorded; X decided. **Rows recorded 2026-12-06** (`feat/audio-rt-output`); X with the owner |
| 4 | **JACK in C.** `_JackInput` / `_JackOutput` swap their Python `_process` for the C callbacks through `jack._lib`; xrun and buffer size in C. | haybale-audio | the Linux GIL rows meet *after* |
| 5 | **PipeWire config folder.** Read which JACK callbacks pipewire-jack runs on the data loop; cancel stress on the C path with the folder off; then C-b. Update the insight. | haybale-audio, `.insights/` | 500 cycles, no hang; folder only with the fallback |
| 6 | *(if X-b)* **Duplex stream per device** on PortAudio. | haybale-audio | one-device runs lose no input at start |

Each haybale-audio slice keeps the Python path's tests and adds tests of the C path that skip
where the package is missing, against fake device drivers (no sound card in CI).

## Decisions (owner, 2026-12-05 and 2026-12-06)

Every choice is decided, each as recommended.

| Choice | Options | Decided |
|---|---|---|
| P: form of the C code | a separate cffi ABI-mode shared library · b in haybale-audio · c API mode · d rtmixer · e child process · f free-threaded | **a** |
| N: home and name | a new repository · b monorepo folder | **a**, `haywire-audiocore` |
| D: dependency | a markers · b extra · c everywhere with sdist | **a** |
| O: platform order | a Linux first · b PortAudio first · c both | **b**, after slice 0 |
| W: Windows wheel | a in 0.1.0 · b later | **a** |
| F: fallback | a automatic · b + settings switch · c + env var | **b** |
| C: PipeWire folder | a keep · b only with the fallback · c remove | **b**, after the cancel stress |
| R: reader wait | a poll · b semaphore | **a** |
| K: input ring depth | a 2 s · b by channels · c setting | **a** |
| X: duplex stream | a two streams · b duplex · c decide after slice 3 | **c** |

Still the owner's at each step: creating the repository, the build tooling's set-up, and every
publish. Nothing in this plan touches `publish.yml` or the monorepo's release flow.
