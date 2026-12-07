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
| Device Out | Takes an output Line; its pull buffer absorbs jitter and clock drift, and the Line plays it. |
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
    DOut->>OutL: pull buffer (drift, prefill)
    OutL->>Dev2: feeder thread writes the sum of every user
```

Where haywire-audiocore's library loads (macOS, Windows, Linux without JACK; the Audio setting
*Python callbacks* off), the input callback is C's: it copies each period into a 2 s ring and
counts, and a reader thread of the stream hands the Line its blocks every half block. The Line's
side of the diagram is the same on both paths; only the thread that calls it differs. A GIL held
for less than the ring loses no input; a longer hold loses what found the ring full, counted as
`missed` (`haybale_audio/io/rt_streams.py`, #323).

The output is C's on the same platforms: the Line's feeder thread writes into a ring the size of
the Device Buffer, and the C callback plays from it, zeros for what it lacks. While the GIL is
held the device plays what the ring holds; the feeder fills it again once it runs. Where the
library is missing, or *Python callbacks* is on, the feeder writes into PortAudio's blocking
stream as before.

Two clocks meet at Device Out: the graph delivers at the input device's clock, and the output
device pulls at its own. Device Out's pull buffer resamples by a few hundred parts per million to
hold its depth; nothing else corrects drift. A burst that runs the buffer more than its prefill
(at least 50 ms) ahead, as when the input catches up after a hold, drops the oldest audio down to
the prefill and counts it in `dropped_frames`: the live output skips once, while Device In keeps
every frame, rather than playing up to a second late from then on.

## Invariants

- **A callback only copies and queues.** It never calls into the graph, takes no graph lock and
  builds no graph values ([ADR 0102](../../adr/0102-lost-audio-is-counted-and-a-silent-device-is-revived.md)).
  A C callback takes no GIL either: it only copies into its ring and counts.
- **Every path is chosen when a Line opens and can be forced back.** The C callback runs where its
  library loads; the Python callbacks stay for every other platform and for the Audio setting
  *Python callbacks* (Barns tab, Audio panel), and Device In's and Device Out's Counters name the
  path (`callback=C`).
- **No loss is silent.** Each place audio can be lost has a counter on the node's status:
  Device In's `lost`, `overflow` and `missed`; Device Out's `stalls`, `late` and `dropped`.
- **Live output never runs late for long**: a burst beyond Device Out's prefill is dropped and
  counted, not queued; a recording keeps it, only the playback skips.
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
- **Every playback start fades in and every dry queue ramps to silence**, 5 ms, in every
  Device Out and every Audio Mixer input, with no setting.
- **A revive names the device it suspends**, or fails with the reason: never a guess.

## What differs per operating system

| | Linux, JACK server | Linux, no JACK server | macOS | Windows |
|---|---|---|---|---|
| Sound system | JACK, one client per stream | PortAudio (ALSA) | PortAudio (Core Audio) | PortAudio (WASAPI, ASIO) |
| Devices coming and going | reported by JACK | refresh only (restarting PortAudio can abort the process) | read again each *Device watch* while no Line is open | as macOS |
| Revive | suspend and resume in place (PipeWire's Pulse layer) | Line closed, users reopen | Line closed, devices read again if no other Line is open, users reopen | as macOS |
| Rate | the server's; Device In converts | the device's | the device's | the device's; WASAPI converts |
| Device Buffer | honoured | honoured; the C output's ring | the C output's ring; on the Python path a quarter is asked of PortAudio, whose own ring makes up the rest (#342) | as Linux without JACK |

On macOS an output opening on the device an input uses can stop the input; the input Line opens
its stream again in place (#343). On the C path the soak saw no stop, only 27–48 ms of input
missed, counted, as the output opens (#323 slice 3). The Windows filter is built but not yet
checked on a Windows machine.

## Pending

- Health states as the user meets them: #349.
- Callbacks in C, so a held GIL loses no input: #323. PortAudio input and output are in C
  (slices 2 and 3); JACK and the PipeWire configuration follow.

## History

The plans that decided this, kept as they were: `workbench/plans/2026-11-24-audio-device-in.md`,
`workbench/plans/2026-11-28-audio-linux-devices.md`,
`workbench/plans/2026-11-28-audio-device-manager.md`, and the measurements in
`workbench/plans/2026-12-04-audio-soak-results.md`.
