---
status: current
doc_template: system-reference
scope: Read before changing or building on haybale-audio's live audio — the mental model of sound systems, the device manager, Lines, Device In and Device Out, how audio loss is counted and how a silent device is revived, what differs per operating system, and the invariants every change keeps
see-also:
  - ../../adr/0099-one-sound-system-per-operating-system.md
  - ../../adr/0100-audio-devices-are-named-per-machine.md
  - ../../adr/0101-one-line-per-device-and-direction.md
  - ../../adr/0102-lost-audio-is-counted-and-a-silent-device-is-revived.md
---

# Live audio in haybale-audio

haybale-audio carries live audio between a graph and the machine's sound devices. The device
manager owns the devices: it names them per machine, opens each one once and shares that stream
with every node, watches whether each device works, and revives one that went silent. Nodes only
take a stream, convert what they need and report what they lost.

What each class and setting does is in its docstring and in the library's generated pages
(`barn/haybale-audio/haybale_audio/docs/`). This page holds what the code can't say: how the
parts fit, and what must stay true.

## Parts

| Part | Responsibility |
|---|---|
| Sound system | Lists the devices and opens streams: JACK on Linux, PortAudio elsewhere ([ADR 0099](../../adr/0099-one-sound-system-per-operating-system.md)). |
| Audio devices (state) | One per app: the per-machine device list, each device's health, the watch for devices coming and going, the open Lines, revive ([ADR 0100](../../adr/0100-audio-devices-are-named-per-machine.md)). |
| Line | One open stream per device and direction, shared by its users; the output Line sums them, the input Line copies each block once for all ([ADR 0101](../../adr/0101-one-line-per-device-and-direction.md)). |
| Device In | Takes an input Line; on its own thread picks channels, converts the rate, reblocks and delivers to Audio Event nodes. |
| Device Out | Takes an output Line and a ring on it; converts, steers the rate against clock drift, and writes into the ring, which the device plays. |
| Audio Devices editor | The device list with health, add and edit, and a fold-out per device: meters, *Listen*, *Test tone*, *Revive*. |

## A block's path

```mermaid
sequenceDiagram
    participant Dev as Device (input)
    participant InL as Input Line
    participant DIn as Device In
    participant G as Graph flow
    participant DOut as Device Out
    participant OutL as Output Line
    participant Dev2 as Device (output)
    Dev->>InL: callback: copy once, queue per user
    InL->>DIn: user queue (2 s, the C callback's ring)
    DIn->>G: channels, rate, reblock; deliver
    G->>DOut: blocks
    DOut->>OutL: its own ring (least latency, raised by holds)
    OutL->>Dev2: callback: the sum of every user's ring
```

Where haywire-audiocore's library loads (macOS, Windows, Linux without JACK), both callbacks are
C's, and no Python runs on the device's thread (`haybale_audio/io/rt_streams.py`, #323):

- **Input.** The callback copies each period into a 2 s ring and counts, and a reader thread of
  the stream hands the Line its blocks every half block. A GIL held for less than the ring loses
  no input; a longer hold loses what found the ring full, counted as `missed`.
- **Output.** Each Device Out writes into a ring of its own, and the callback, the library's
  mixer, plays the sum of the rings. The rings are the only buffer between the graph and the
  device: PortAudio is asked for its lowest latency, and a GIL held for less than what a ring
  holds plays on. A ring that runs dry plays silence while the others play on, and counts it.

Where the library does not load, PortAudio's blocking streams run instead, each with a thread of
its own (`haybale_audio/io/portaudio_system.py`): PortAudio's ring holds the Minimum latency, and
the thread writes the sum of the users' rings into it. JACK's process callback is still Python's
and sums the same rings (`haybale_audio/io/rings.py`). The Line's side is the same on every path.

## The buffer follows the load

Two words, kept apart:

- **Latency** is what you hear: the time from a block written to Device Out until it sounds. It
  is measured, never set: what the buffer holds and the device's own latency.
- **Buffer** is the tank in front of the device: Device Out's ring, and what it holds now.

Whatever holds the interpreter (UI work, a collection, an import, a slow node, a model loading)
delays the flow, and the device then plays only what the buffer holds. No buffer plays clean with
less than the longest hold, so Device Out does not guess it: the device's Minimum latency is the
*least* latency, and the buffer grows with the load (`haybale_audio/io/device.py`,
`DeviceOutput`; the design: `workbench/plans/2026-12-07-audio-one-buffer-design.md`).

- **The least latency.** The Minimum latency (the device's, in Audio devices) is the least
  latency heard, the device's own included (what the stream reports: one period on JACK).
  Playback starts once the buffer holds the setting less the device's latency, and at least a
  device period, or a block where that is longer. A setting of 80 ms on a device with 20 ms of its
  own fills the buffer to 60 ms. Where the device's latency and a period take more than the
  setting, they are the least, and the log says so. Within its first second, the flow's catch-up
  of its own start (the device took long to open) is skipped, not kept.
- **Growing.** After a hold longer than the buffer's fill, the ring runs dry: one dropout. The
  flow then writes what it owes at once, the writer puts the floor's silence (a block or a device
  period, and 20 ms of the flow's jitter) in front of it (joining the dropout's own), and the ring
  keeps both: the buffer has grown by the hold and the floor, and holds as long play clean.
- **How far: Buffer growth.** The buffer grows by the Buffer growth at most (500 ms by default,
  up to 2000) above its least latency: the writer reads the ring's fill when what it wrote since
  could reach that ceiling, and skips the part of a catch-up beyond it, counted in
  `dropped_frames`; Device In keeps every frame. At 0 the buffer never grows (`fixed`): no silence
  goes in front of a catch-up, the catch-up refills the ring to the least latency alone, and every
  hold is a dropout. A ring holds at least 2 s, and a larger growth takes a larger ring; a buffer
  grown beyond a smaller growth is cut at once, one dropout. The buffer can only keep a catch-up
  the graph delivers: Device In delivers up to the 2 s its input keeps, but the Audio Clock and
  the File Player skip a backlog of more than 0.5 s (`RESYNC_AFTER`), so in a graph they pace the
  growth bridges holds of 0.5 s at most; an Audio Mixer they tick skips a longer catch-up too
  (below).
- **Holding.** A rate controller (`LatencyController`) holds the ring's fill at the producer's
  longest delay of the last Drain delay (30 s by default) and the floor, at most the ceiling less
  the floor and at most what the catch-up brought (it never stretches the audio up towards a hold
  whose catch-up the graph skipped), or at the least latency once no such delay came. Its PI part resamples by at most
  0.1 % (1 ms a second, which nobody hears) and lands without undershooting.
- **How fast: Buffer drain and Drain delay.** Once no hold as long came for the Drain delay, the
  grown buffer drains at the Buffer drain (5 ms a second by default, up to 20), by playing that
  much faster: 0.5 %, 9 cents higher. The speed eases in and out at 0.2 % a second, so the pitch
  never jumps, and the PI part takes over for the last 10 ms and a period. At 0 the grown part is
  cut at once instead: the ring starts again from empty, one dropout. The log says when it drains
  and when it is back, from `LatencyController.seconds_to`.
- **Where they are set.** The Minimum latency is the device's (Audio devices): what the device
  needs. Buffer growth and Buffer drain are Audio settings, and each Device Out can set its own
  (`shadow()`): what the listener accepts. The Drain delay is Audio's alone.
- **Clock drift.** Two clocks meet at Device Out: the graph delivers at the input device's clock,
  and the output device plays at its own. The same controller absorbs their difference; nothing
  else corrects drift.
- **The cause.** Device Out notes the producer's delays (the time between two writes) and asks a
  ticker thread, which asks to sleep 5 ms and wakes late by as long as the interpreter was held,
  whether the program was busy meanwhile (`haybale_audio/io/hold_watch.py`): the log then tells a
  busy program from a slow graph. It runs only while a Device Out plays, at 0.3 % of a core
  (1 ms cost 0.9 % and told no hold that can drop out apart better).
- **The watch.** Each open device has one thread that looks every 100 ms (`WATCH_SECONDS`): at
  the stream's health, and at each Device Out's buffer. The C callback cannot call into Python,
  so Python looks; a dry ring raises a flag that stays up until read, and its silence is counted
  in C, so no dropout is missed between looks.
- **Changing the latency** while it plays applies at once: the ring starts again from empty and
  plays once it holds the new least latency, one dropout. A new growth, drain or drain delay
  applies at once too, without a dropout unless the buffer grew beyond the new growth.

### An Audio Mixer's inputs

An Audio Mixer puts a queue in front of Device Out for each source (`PullBuffer`,
`haybale_audio/dsp/buffer.py`): its source delivers on its own flow, and each tick of the clock
takes one block from every input. Its least is the mixer's Prefill (8 blocks, 43 ms at 48 kHz).
After a hold, the clock's catch-up ticks and the source's catch-up blocks race on their own
threads (ADR 0064), and the input follows the load by Device Out's rules (#452):

- **Growing.** The mixer tells each input how long it waited for a tick. When the clock's
  catch-up comes first and the input runs dry within it, the source's catch-up comes after: the
  input keeps it, up to the Buffer growth above its Prefill, and plays a block and 20 ms more of
  silence first (joining the dropout's own). Waits as long then play clean, in the mixer and in
  Device Out. The cost: such a wait raises the latency twice, in the input and in Device Out's
  ring, since both had to cover it. An input that runs dry with no wait (its source stopped, or
  came late on its own) plays again at its Prefill, and so does one a wait in the mixer's first
  second ran dry: the first block takes the device's Line, which no later wait repeats (Device
  Out's own start is skipped the same way).
- **Holding and draining.** The input holds the longest wait of the last Drain delay and that
  floor, at most what it grew to; once no wait came for the Drain delay, it drains at the Buffer
  drain by playing faster, easing in and out as Device Out's ring does (`Glide`), or at 0 it is
  cut back at once, cross-faded.
- **A skipped wait.** A clock more than 0.5 s behind skips what it owes and ticks at its pace
  again; a source that keeps its backlog (Device In, up to 2 s) still delivers it. When the tick
  after a wait over 0.5 s comes at its pace, the mixer tells every input to skip the catch-up too:
  for a second, whatever stands above what the input held is cut, cross-faded, and the log counts
  it. Without it the input played a second late for about 16 minutes. A Device In as the tick
  ticks what it owes back to back, and nothing is skipped.
- **Refilling after a skip.** The clock and each File Player skip their backlog on their own
  threads, at different moments, so a source can end up behind the clock by up to what its input
  held (#491). At the end of that second, an input more than two blocks below what it held (its
  Prefill, or what it grew to; `BAND_BLOCKS`, the jitter of a tick, as for the cut) plays silence,
  cross-faded, until it holds that again: one short gap right after the hold's own, in place of a
  dropout at the next wait longer than what it held. Without it the input climbed back at the drift
  controller's 1 ms a second, about 35 s. The gap is not a dropout: the status does not count it,
  and the log names it with its silence. An input within two blocks of what it held, or cut back to
  it, plays on.
- **Where they are set.** Audio settings' Buffer growth, Buffer drain and Drain delay, for every
  input, from its next start; the Prefill is the mixer's.

## What the nodes show and what the log says

A node's status is one word, written only when the state changes: `Playing`, `Listening`,
`Dropouts`, or what it waits for. A playing graph that changes nothing sends the browser
nothing. The numbers go to the log, each line naming the node and its device (`Device Out
'Mic-2Hole' on 'BlackHole 2ch'`):

| Level | What |
|---|---|
| WARNING | each dropout, related to the buffer, written a second after it so its catch-up has come: the silence played, the hold it followed (the longest delay of the producer around it, never a later one such as the catch-up's jitter) and what the buffer held before that hold, and how far the buffer grew, or that the graph skipped what it owed; dropouts within that second are summed into the line, and while dropouts go on one line in 5 s sums them; a line names a hold only once, and one that played less than a millisecond of silence is none. A stall, which no buffer helps. When the dropouts end, a summary with the Minimum latency, or the Buffer growth where it would have helped, that would have played them clean (`PlaybackLog`). Device In's lost input, as before (`DropoutWatch`). |
| INFO | a device opens (its format and its own latency); playback or a recording starts; the buffer has grown, and what its drain waits for (the Drain delay with no hold, each hold restarting it, so no time); back at its least latency. The buffer has grown once its fill stands above the least latency, 10 ms and a period (`DeviceOutput.grown`), and is back only once the fill is within a period of the least latency, 10 ms lower (`BACK_MARGIN_S`): a fill that hovers at the line, held there by recurring holds, logs one line, not one at each crossing |
| DEBUG | every 5 s while it plays or records: the latency, the buffer, its growth, the longest hold of the Drain delay and how much the buffer has to spare over it, the period, the counts |

An Audio Mixer's status is one word too: `Playing`, `Dropouts` (an input ran dry twice within
10 s), or `Idle`. Its log names the input (`Audio Mixer In 0`): at WARNING each wait for a tick
over 50 ms, each dropout after a wait (the silence, the wait, what the input held and what it grew
to), what a skip cut, a refill after it (the silence, and how far below what it held the input
stood), and blocks dropped when no tick came; at INFO an input that plays again after its source
stopped, and one back at its Prefill; at DEBUG, every 5 s, each input's numbers, `refilled` among
them.

For example, through three holds with a growth of 200 ms, the last one skipped by a clock:

```text
INFO    Device Out 'System default' on 'MacBook Pro Speakers': 2 ch at 48[kHz], latency 33[ms] set=20[ms] min=28[ms] | buffer 10[ms] (growth=200[ms] drains=5[ms/s] delay=30[s])
WARNING Device Out 'System default' on 'MacBook Pro Speakers': dropout, 107[ms] of silence: no delivery for 125[ms]; buffer held 10[ms]. It grew to 143[ms]: holds up to that play clean.
INFO    Device Out 'System default' on 'MacBook Pro Speakers': latency 166[ms]; buffer 143[ms]: drains at 5[ms/s] once 30[s] pass with no hold over 11[ms]
WARNING Device Out 'System default' on 'MacBook Pro Speakers': dropout, 209[ms] of silence: no delivery for 351[ms]; buffer held 143[ms]. It grew by its growth of 200[ms]: longer holds still drop out.
WARNING Device Out 'System default' on 'MacBook Pro Speakers': dropout, 600[ms] of silence: no delivery for 806[ms]; buffer held 200[ms]. It did not grow: the graph skipped what it owed (a clock or file player over 0.5[s] behind).
WARNING Device Out 'System default' on 'MacBook Pro Speakers': dropouts ended: 3 in 20[s], 917[ms] of silence; longest hold 806[ms], buffer 10 to 200[ms]. Would have played clean: Minimum latency 854[ms] (the graph skipped what it owed, so no growth keeps it).
```

Which of them reach the log is haybale-audio's log level (Properties, Debug, Log Levels): by
default it follows the global level, WARNING. The badge names a dropout's cause and what to
change, without numbers; the Counters setting changes only when a count does; the Farmhand
status tool reports every counter. The Audio Devices editor's fold-out shows the meters, the
format and the dropouts once there are any.

## Invariants

- **A callback only copies and queues.** It never calls into the graph, takes no graph lock and
  builds no graph values ([ADR 0102](../../adr/0102-lost-audio-is-counted-and-a-silent-device-is-revived.md)).
  A C callback takes no GIL either: it only copies into its ring and counts.
- **Every path is chosen when a Line opens.** The C callbacks run where their library loads,
  PortAudio's blocking streams everywhere else; Device In's Counters name the path (`callback=C`).
- **No loss is silent.** Each place audio can be lost has a counter, in the node's Counters:
  Device In's `lost`, `overflow` and `missed`; Device Out's `stalls`, `late` and `dropped`.
- **Live output has one buffer per stage that delivers on its own clock**: Device Out's ring, up
  to its least latency and the Buffer growth, and, in a graph with an Audio Mixer, each input's
  queue in front of it, up to its Prefill and the Buffer growth. A catch-up beyond the growth is
  skipped and counted, never queued in front of the ring; one the tick clock skipped is skipped by
  the mixer's inputs too, so a hold never stays as latency; a recording keeps it, only the
  playback skips.
- **The buffer only grows after a dropout, and only drains once no hold as long came for the
  Drain delay**: by the rate controller at the Buffer drain, or at 0 by one cut. A grown buffer
  trimmed at once made every following hold drop out (#375).
- **Numbers go to the log, not to a node.** A node's status and badge change only when its
  state does; the numbers are log lines at the library's log level.
- **One Line per device and direction**, opened on the whole device at its own rate; each user
  converts for itself, on its own thread.
- **The grace period pauses, never closes**: a paused Line runs no callback, so no stream needs
  the interpreter while a run's stop collects garbage.
- **Users carry on when a device returns**, without a graph restart. A closed Line never opens
  again; its users take a new one.
- **Graphs store the user's device name**; a saved machine name still opens its device; a name
  matches exactly or by a trailing number, never by a guess between two.
- **No JACK client's thread is cancelled** by PipeWire: the studio runs under a PipeWire
  configuration of its own (`.insights/project_pipewire_jack_cancel_hang.md`).
- **Every playback start fades in**, 5 ms, in every Device Out and every Audio Mixer input, with
  no setting. A dry Audio Mixer input ramps to silence, and a cut one cross-fades; a dry Device
  Out ring plays silence at once, since the device's callback only reads it.
- **A revive names the device it suspends**, or fails with the reason: never a guess.
- **PortAudio is never read while it restarts.** Every query of its device list, every stream
  open and the restart hold one lock (`_PORTAUDIO`, `haybale_audio/io/portaudio_system.py`); a
  query during a restart crashes the process with a segmentation fault, not an exception (#641).
- **A disabled Audio devices state leaves no thread of its own running**: `on_disable` returns
  once its watch and its revive threads have ended, waiting for them outside the state's lock,
  which they take on their way out (#644).

## What differs per operating system

| | Linux, JACK server | Linux, no JACK server | macOS | Windows |
|---|---|---|---|---|
| Sound system | JACK, one client per stream | PortAudio (ALSA) | PortAudio (Core Audio) | PortAudio (WASAPI, ASIO) |
| Devices coming and going | reported by JACK | refresh only (restarting PortAudio can abort the process) | read again each *Device watch* while no Line is open | as macOS |
| Revive | suspend and resume in place (PipeWire's Pulse layer) | Line closed, users reopen | Line closed, devices read again if no other Line is open, users reopen | as macOS |
| Rate | the server's; Device In converts | the device's | the device's | the device's; WASAPI converts |
| Minimum latency | JACK's period, and Device Out's ring the rest | the device's latency, and the ring the rest (PortAudio's own ring holds it without the C library) | as Linux without JACK | as Linux without JACK |

On macOS an output opening on the device an input uses can stop the input; the input Line opens
its stream again in place (#343). The Windows filter is built but not yet checked on a Windows
machine.

## Pending

- Health states as the user meets them: #349.
- Callbacks in C, so a held GIL loses no audio: #323. PortAudio input (slice 2) and output (one
  buffer and latency that follows the load, steps 2 and 3 of
  `workbench/plans/2026-12-07-audio-one-buffer-design.md`) are in C; JACK's output callback (#434)
  and the PipeWire configuration follow.

## History

The plans that decided this, kept as they were: `workbench/plans/2026-11-24-audio-device-in.md`,
`workbench/plans/2026-11-28-audio-linux-devices.md`,
`workbench/plans/2026-11-28-audio-device-manager.md`,
`workbench/plans/2026-12-07-audio-one-buffer-design.md`, and the measurements in
`workbench/plans/2026-12-04-audio-soak-results.md` and
`workbench/plans/2026-12-07-audio-regression-macos.md`.
