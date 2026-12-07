# Device Out

Plays audio blocks on a sound device

Plays each block on an output device.

The first block opens the device at its own sample rate, on all of its channels; blocks are
converted to it, a mono block plays on both speakers of a stereo device and a stereo block on
the first two channels of a larger one. Several Device Outs on one device, in one graph or in
several, play together: each has its own queue and Prefill, and the device plays their sum.
When the last one stops, the device stops playing at once but stays open for the Grace period
(a setting of Audio), so a graph started again plays at once.

The Device menu lists System default and the devices added in Audio devices. The graph saves
the name the device has there, so on another machine it plays on the device added there under
that name. A graph saved before devices were added names the sound card itself: it still plays
on it, and the badge says to add it in Audio devices.

A badge on the node says when its device does not work now: not plugged in, not added on
this machine, or silent (open, but it takes no audio for 2 s). A silent device is revived by
itself, again and again at longer intervals while it stays silent, and Audio devices offers
*Revive*; the badge says while it is reviving, and why a revive failed. It follows the device
while the graph is open, running or not.

Playback starts once the prefill is queued and restarts after a stall. A producer clock that
differs slightly from the device clock is absorbed by adjusting the conversion ratio.

The status shows what plays: `Playing · 2 ch · 48 kHz · 48 ms`, with the device's channels, its
sample rate and the latency, the queue and the Device Buffer together. Crackling means the
device was not fed in time. When it happens again within 10 s, the status says `Dropouts`
until 10 s pass without one, and the badge names the cause and what to change. A single one
is counted (Counters) and logged, not shown. The causes:

- *the graph delivers audio late*: the flow did not deliver blocks fast enough. Raise Prefill.
- *the device ran dry*: the program was busy longer than the Device Buffer. Raise the Device
  Buffer in Audio devices.

While its device is silent the status says `Reviving the device`, or `Not working` when the
revive failed. Audio devices shows the counts of each device. The Counters setting holds
the node's own counts as `stalls=0 late=0 dropped_frames=0 dropped_blocks=0 callback=C`, the
last saying which callbacks play: C ones, which keep playing what the Device Buffer holds while
Haywire is busy, or Python ones, where the C library is missing or the Audio setting *Python
callbacks* asks for them; promote it to config to show it on the card, or to an outlet to read
it in the graph.

The Device Buffer is the device's, set where the device is added in Audio devices (300 ms for
System default and a device not added). The device takes a whole period at once, so the queue
and the Device Buffer must hold one period and about 20 ms of the flow's jitter, or playback
stalls on every period; the node then says to raise Prefill before it stalls. On Linux the
Device Buffer is at least two of PipeWire's periods, which holds it. With the C callbacks the
Device Buffer is a ring the device plays from: it holds at most the Device Buffer (at least
two periods of 256 frames) and one period more, and it delays only as much as is queued, so a
large Device Buffer rides out longer pauses without playing later. With Python callbacks on
macOS the device plays about the Device Buffer, in steps: 300 ms plays about 420 ms, 20 ms
about 30 ms, and nothing below about 25 ms (40 ms on the built-in speakers). Audio devices
shows the latency the device plays.

A device that goes away, or is not plugged in when the graph starts, does not stop the run:
the status says what it waits for, the blocks are dropped, and playback carries on
once the device is back. On Linux a device plugged in is listed at once, without a refresh.

Inputs:
    write: Queue the block on `audio` (wire it to an Audio Event's Block Ready)
    stop: Close the device; the next `write` opens it again
    audio: The block to play

Outputs:
    next: Control flow after a block is queued
    depth: Frames queued for the device

## Inlets

- **Write** · `AUDIO_EXEC` — Signal for sequencing the nodes of an audio flow
- **Stop** · `EXEC` — Signal for controlling execution flow between nodes
- **Audio** · `AUDIO` — Block to play

## Config

- **Status** · `STRING` — What the node does now, with one state word first: Listening or Playing, Dropouts, Waiting for the device, Reviving the device, Not working, Stopped, Error. On the card by default; promote it to an outlet to read it in the graph.

## Outlets

- **Next** · `AUDIO_EXEC` — Signal for sequencing the nodes of an audio flow
- **Depth** · `INT` — Whole number

## Settings

- **Device** (output) · default `'System default'` — Output device to play on: System default, or a device added in Audio devices, with its channels and sample rate. The graph saves the device's name, so it finds the device on another machine once it is added there. On Linux the list is always current. On macOS and Windows the refresh button reads the devices again, for one plugged in since the studio started; it works only while no audio node of the studio is running.
- **Prefill** (output) · default `8` — Blocks queued before playback starts and kept queued. More blocks ride out longer stalls of the flow, with more delay. With the device's buffer (its Device Buffer in Audio devices) they must hold one device period and about 20 ms more; the node says when they don't.
- **Status** (output) · default `'Idle'` — What the node does now, with one state word first: Listening or Playing, Dropouts, Waiting for the device, Reviving the device, Not working, Stopped, Error. On the card by default; promote it to an outlet to read it in the graph.
- **Counters** (output) · default `''` — What went wrong in playback since it started, as name=count pairs: stalls=0 late=0 dropped_frames=0 dropped_blocks=0 callback=C. stalls: restarts after the graph delivered late; late: the times the device ran dry; dropped_frames: frames dropped because the queue was full or a burst ran it far ahead; dropped_blocks: blocks dropped while the device was not there; callback: C or Python, which callbacks play (Audio settings, Python callbacks). Promote it to config to show it on the card, or to an outlet to read it in the graph.

## Reference

- Ports: `write` (`haybale-audio:type:AUDIO_EXEC`), `stop` (`haywire-core:type:EXEC`), `audio` (`haybale-audio:type:AUDIO`), `next` (`haybale-audio:type:AUDIO_EXEC`), `depth` (`haywire-core:type:INT`), `output.status` (`haywire-core:type:STRING`)
- Settings: `output.device`, `output.prefill`, `output.status`, `output.counters`
