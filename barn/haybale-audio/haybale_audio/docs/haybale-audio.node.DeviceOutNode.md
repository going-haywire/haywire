# Device Out

Plays audio blocks on a sound device

Plays each block on an output device.

The first block opens the device at its own sample rate, on all of its channels; blocks are
converted to it, a mono block plays on both speakers of a stereo device and a stereo block on
the first two channels of a larger one. Several Device Outs on one device, in one graph or in
several, play together: each has its own buffer, and the device plays their sum.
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

Each block goes straight into the node's buffer, which the device plays from without Haywire's
help: while Haywire is busy, the device plays what the buffer holds. The latency follows the
load. The device's Minimum latency (set where the device is added in Audio devices) is the
least latency heard, the device's own latency included: playback starts once the buffer holds
the rest, and at least a device period. When Haywire is busy longer than the buffer holds, the
device runs dry once (a dropout), the buffer keeps what the graph then delivers at once, and
the latency has risen to the hold: holds as long play clean. Once no hold as long came for
30 s, the latency glides back to the minimum by 1 ms a second, which nobody hears. The buffer
holds at most 500 ms; a longer hold skips what does not fit. The same glide absorbs a producer
clock that differs slightly from the device clock. A change of the Minimum latency applies at
once, with one dropout.

The status shows what plays: `Playing · 2 ch · 48 kHz · latency 40 ms (minimum 40)`, with the
device's channels, its sample rate, the latency now and its minimum, each what the buffer holds
and the device's own latency: the minimum is the Minimum latency set. Where the device's own
latency and a period take more, the status says so: `minimum 25: the device takes 20 ms and
the buffer at least 5, more than the 15 set`. While a hold raised it, the status says when and
why: `latency 128 ms (minimum 40): raised at 12:03:10 after the program was busy for 80 ms;
back to 40 ms within 2 minutes if it doesn't happen again`, or that the graph delivered nothing
for that long. A hold longer than the buffer holds names the ceiling. Crackling means the
device was not fed in time. When it happens again within 10 s, the status says `Dropouts`
until 10 s pass without one, and the badge names the cause, with its numbers. A single one is
counted (Counters) and logged, not shown. The causes:

- *the graph stops delivering audio*: the flow delivered nothing for a while, and the buffer
  ran empty. The badge gives the longest delay.
- *the device ran dry*: Haywire was busy longer than the latency. The badge gives the hold and
  the latency; raise the Minimum latency to start where the holds need.

While its device is silent the status says `Reviving the device`, or `Not working` when the
revive failed. Audio devices shows the counts of each device. The Counters setting holds
the node's own counts as `stalls=0 late=0 dropped_frames=0 dropped_blocks=0`; promote it to
config to show it on the card, or to an outlet to read it in the graph.

Where haywire-audiocore has no build for the machine, PortAudio's own buffer holds the
Minimum latency, in coarse steps.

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
- **Status** (output) · default `'Idle'` — What the node does now, with one state word first: Listening or Playing, Dropouts, Waiting for the device, Reviving the device, Not working, Stopped, Error. On the card by default; promote it to an outlet to read it in the graph.
- **Counters** (output) · default `''` — What went wrong in playback since it started, as name=count pairs: stalls=0 late=0 dropped_frames=0 dropped_blocks=0. stalls: restarts after the graph stopped delivering; late: the times the buffer ran dry while it played (checked 10 times a second); dropped_frames: frames lost, played as silence when the buffer lacked them or not queued when it was full; dropped_blocks: blocks dropped while the device was not there. Promote it to config to show it on the card, or to an outlet to read it in the graph.

## Reference

- Ports: `write` (`haybale-audio:type:AUDIO_EXEC`), `stop` (`haywire-core:type:EXEC`), `audio` (`haybale-audio:type:AUDIO`), `next` (`haybale-audio:type:AUDIO_EXEC`), `depth` (`haywire-core:type:INT`), `output.status` (`haywire-core:type:STRING`)
- Settings: `output.device`, `output.status`, `output.counters`
