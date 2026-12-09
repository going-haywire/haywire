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

## Latency that follows the load

Whatever holds the interpreter (UI work, a collection, an import, a slow node) delays the flow,
and the device then plays only what its ring holds. No ring plays clean with less than the
longest hold, so Device Out does not guess it: its latency setting is the *least* latency, and
the load raises it (`haybale_audio/io/device.py`, `DeviceOutput`; the design:
`workbench/plans/2026-12-07-audio-one-buffer-design.md`).

- **The least latency.** The setting, the device's Minimum latency, is the least latency heard,
  the device's own included (what the stream reports: one period on JACK). Playback starts once
  the ring holds the setting less the device's latency, and at least a device period, or a block
  where that is longer. A setting of 80 ms on a device with 20 ms of its own fills the ring to
  60 ms, and the status says `minimum 80`. Where the device's latency and a period take more than
  the setting, they are the least, and the status says so. Within its first second, the flow's
  catch-up of its own start (the device took long to open) is skipped, not kept as latency.
- **Rising.** After a hold longer than the ring's fill, the ring runs dry: one dropout. The flow
  then writes what it owes at once, the writer puts the floor's silence (a block or a device
  period, and 20 ms of the flow's jitter) in front of it (joining the dropout's own), and the ring
  keeps both: the latency has risen to the hold and the floor, and holds as long play clean.
- **How far: the Maximum latency.** The latency heard rises to the Maximum latency at most (500 ms
  by default, up to 2000), the device's own latency included as in the minimum: the writer
  reads the ring's fill when what it wrote since could reach that ceiling, and skips the part of
  a catch-up beyond it, counted in `dropped_frames`; Device In keeps every frame. A maximum at or
  below the least latency keeps the latency there (`fixed`): no silence is put in front of a
  catch-up, and every hold is a dropout. Each ring holds 2 s, so a change of the maximum takes no
  new ring; a latency above a lowered maximum is cut at once, one dropout.
- **Falling.** A rate controller (`LatencyController`) holds the ring's fill at the producer's
  longest delay of the last 30 s and the floor, at most the ceiling less the floor, or at the
  least latency once no such delay came. Its PI part resamples by at most 0.1 % (1 ms a second,
  which nobody hears) and lands without undershooting.
- **How fast: the Return speed.** Once no hold as long came for 30 s, a raised latency returns
  at the Return speed (5 ms a second by default, up to 20), by playing that much faster: 0.5 %,
  9 cents higher. The speed eases in and out at 0.2 % a second, so the pitch never jumps, and the
  PI part takes over for the last 10 ms and a period. At 0 the excess is cut at once instead: the
  ring starts again from empty, one dropout. The status says when the latency is back, from
  `LatencyController.seconds_to`.
- **Where they are set.** The Minimum latency is the device's (Audio devices). The Maximum
  latency and the Return speed are Audio settings, and each Device Out can set its own
  (`shadow()`): the minimum is what the device needs, the other two what the listener accepts.
- **Clock drift.** Two clocks meet at Device Out: the graph delivers at the input device's clock,
  and the output device plays at its own. The same controller absorbs their difference; nothing
  else corrects drift.
- **The cause.** Device Out notes the producer's delays (the time between two writes) and asks a
  1 ms ticker thread whether the interpreter was held meanwhile (`haybale_audio/io/hold_watch.py`):
  its status then tells a busy program from a slow graph, with the time and the numbers.
- **Changing the latency** while it plays applies at once: the ring starts again from empty and
  plays once it holds the new least latency, one dropout. A new maximum or return speed applies
  at once too, without a dropout unless the latency is above the new maximum.

## How much the nodes say

The status of Device In and Device Out, and the numbers in the Audio Devices editor's fold-outs,
follow Audio's *Diagnostics* setting, which each of the two nodes can set for itself
(`haybale_audio/manager/diagnostics.py`). *Warnings*, the default, shows the state word alone
(`Playing`, `Listening`) while all is well, and the numbers while something is wrong: dropouts
within the last 10 s, or a latency the load raised. *Quiet* shows the state word alone, *Verbose*
the numbers always. The device badge names every dropout's cause at each level, and the Farmhand
status tool reports every counter whatever the level. A short status changes only when the state
does, so a quiet graph sends the browser nothing.

## Invariants

- **A callback only copies and queues.** It never calls into the graph, takes no graph lock and
  builds no graph values ([ADR 0102](../../adr/0102-lost-audio-is-counted-and-a-silent-device-is-revived.md)).
  A C callback takes no GIL either: it only copies into its ring and counts.
- **Every path is chosen when a Line opens.** The C callbacks run where their library loads,
  PortAudio's blocking streams everywhere else; Device In's Counters name the path (`callback=C`).
- **No loss is silent.** Each place audio can be lost has a counter on the node's status:
  Device In's `lost`, `overflow` and `missed`; Device Out's `stalls`, `late` and `dropped`.
- **Live output has one buffer**: Device Out's ring, up to the Maximum latency. A catch-up beyond
  it is skipped and counted, never queued in front of the ring; a recording keeps it, only the
  playback skips.
- **The latency only rises after a dropout, and only falls once no hold as long came for 30 s**:
  by the rate controller at the Return speed, or at speed 0 by one cut. A raised latency trimmed
  at once made every following hold drop out (#375).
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
  no setting. A dry Audio Mixer input ramps to silence; a dry Device Out ring plays silence at
  once, since the device's callback only reads it.
- **A revive names the device it suspends**, or fails with the reason: never a guess.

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
