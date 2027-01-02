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
help: while Haywire is busy, the device plays what the buffer holds. The latency is what you
hear: what the buffer holds and the device's own latency. The device's Minimum latency (set
where the device is added in Audio devices) is the least latency: playback starts once the
buffer holds it less the device's own, and at least a device period. A change of it applies at
once, with one dropout.

The buffer follows the load. When Haywire is busy longer than the buffer holds, the device runs
dry once (a dropout), the buffer keeps what the graph then delivers at once, and it has grown by
the hold: holds as long play clean. Three settings say how far and how fast; they apply at once:

- *Buffer growth (ms)*, 500 by default, up to 2000: how far the buffer may grow above the
  minimum. The rest of a longer catch-up is skipped. 0: it never grows, the latency stays at
  the minimum and every such hold is a dropout. A buffer grown beyond a smaller growth is cut,
  with one dropout. Follows Audio settings until set here.
- *Buffer drain (ms/s)*, 5 by default, up to 20: once no hold as long came for the Drain delay,
  the grown buffer drains back to the minimum at this speed, the device playing that much
  faster meanwhile (5 ms/s is 0.5 % faster, 9 cents higher; it eases in and out). 0 cuts the
  grown part at once, with one dropout. The same steering absorbs a producer clock that
  differs slightly from the device clock. Follows Audio settings until set here.
- *Drain delay (s)*, 30 by default: Audio's alone, for every Device Out.

The status says what the node does, in one word: `Playing`, `Dropouts`, or what it waits for.
It changes only when that does. The numbers (the latency, why and how far the buffer grew,
when it drains) go to the log, naming the node and its device, at the level Audio's log level
lets through (Properties, Debug, Log Levels): dropouts as warnings, playback starting and the
buffer growing and draining as info, the numbers every 5 s as debug. Crackling means the
device was not fed in time. When it happens again within 10 s, the status says `Dropouts`
until 10 s pass without one, and the badge names the cause and what to change. A single one
is counted (Counters) and logged, not shown. The causes:

- *the graph stops delivering audio*: the flow delivered nothing for a while, and the buffer
  ran empty.
- *the device ran dry*: Haywire was busy longer than the latency. Raise the Minimum latency to
  start where the holds need, or, where the Buffer growth is 0, raise that to let the buffer
  grow.

While its device is silent the status says `Reviving the device`, or `Not working` when the
revive failed. Audio devices shows the counts of each device. The Counters setting holds
the node's own counts as `stalls=0 late=0 dropped_frames=0 dropped_blocks=0`; promote it to
config to show it on the card, or to an outlet to read it in the graph. It changes only when a
count does.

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
    depth: Frames queued for the device, every 0.5 s

## Inlets

- **Write** · `AUDIO_EXEC` — Queues the block on Audio for the device, opening it if closed
- **Stop** · `EXEC` — Closes the device; the next Write opens it again
- **Audio** · `AUDIO` — Block to play

## Config

- **Status** · `STRING` — What the node does now, with one state word first: Listening or Playing, Dropouts, Waiting for the device, Reviving the device, Not working, Stopped, Error. On the card by default; promote it to an outlet to read it in the graph.

## Outlets

- **Next** · `AUDIO_EXEC` — Fires after each queued block
- **Depth** · `INT` — Frames queued for the device, written every 0.5 s

## Settings

- **Device** (output) · default `'System default'` — Output device to play on: System default, or a device added in Audio devices, with its channels and sample rate. The graph saves the device's name, so it finds the device on another machine once it is added there. On Linux the list is always current. On macOS and Windows the refresh button reads the devices again, for one plugged in since the studio started; it works only while no audio node of the studio is running.
- **Status** (output) · default `'Idle'` — What the node does now, with one state word first: Listening or Playing, Dropouts, Waiting for the device, Reviving the device, Not working, Stopped, Error. On the card by default; promote it to an outlet to read it in the graph.
- **Counters** (output) · default `''` — What went wrong in playback since it started, as name=count pairs: stalls=0 late=0 dropped_frames=0 dropped_blocks=0. stalls: restarts after the graph stopped delivering; late: the times the buffer ran dry while it played (checked 10 times a second); dropped_frames: frames lost, played as silence when the buffer lacked them or not queued when it was full; dropped_blocks: blocks dropped while the device was not there. Promote it to config to show it on the card, or to an outlet to read it in the graph.
- **Buffer growth (ms)** (output) · default `None` — How far this node's buffer may grow above the device's Minimum latency, in milliseconds, after Haywire was busy longer than the buffer holds; the rest of the catch-up is skipped. 0: it never grows, the latency stays at the minimum and every such hold is a dropout. Follows Audio settings until set here; applies at once, and a buffer grown beyond a smaller growth is cut, with one dropout.
- **Buffer drain (ms/s)** (output) · default `None` — How fast a grown buffer drains back to the minimum, in milliseconds a second, once Audio's Drain delay passed without a hold as long: the device plays that much faster meanwhile (5 ms/s: 0.5 %, 9 cents higher). 0: the grown part is cut at once, with one dropout. Follows Audio settings until set here; applies at once.

## Reference

- Ports: `write` (`haybale-audio:type:AUDIO_EXEC`), `stop` (`haywire-core:type:EXEC`), `audio` (`haybale-audio:type:AUDIO`), `next` (`haybale-audio:type:AUDIO_EXEC`), `depth` (`haywire-core:type:INT`), `output.status` (`haywire-core:type:STRING`)
- Settings: `output.device`, `output.status`, `output.counters`, `output.buffer_growth_ms`, `output.buffer_drain_ms_s`
