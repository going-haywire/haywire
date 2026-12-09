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
the latency has risen to the hold: holds as long play clean. The same glide that brings it
back absorbs a producer clock that differs slightly from the device clock. A change of the
Minimum latency applies at once, with one dropout.

Two settings say how far and how fast; each follows Audio settings until the node sets its own,
and applies at once:

- *Maximum latency (ms)*, 500 by default: the highest latency heard a hold raises it to, the
  device's own included. What would raise it higher is skipped. At or below the Minimum
  latency, 0 included, the latency stays at the minimum and every hold is a dropout. A latency
  above a lowered maximum is cut, with one dropout.
- *Return speed (ms/s)*, 5 by default, up to 20: once no hold as long came for 30 s, the
  latency returns to the minimum at this speed, playing that much faster meanwhile (5 ms/s is
  0.5 % faster, 9 cents higher; it eases in and out). 0 cuts the excess at once after the 30 s,
  with one dropout.

*Diagnostics* says how much the status shows; it follows Audio settings until set here.
*Warnings* (the default) shows `Playing` while all is well, and the numbers while something
is wrong: dropouts, or a latency a hold raised. *Quiet* shows the state alone, *Verbose* the
numbers always. The numbers are `Playing · 2 ch · 48 kHz · latency 40 ms (minimum 40, maximum
500)`: the device's channels, its sample rate, the latency now, its minimum and its maximum,
each counting the device's own latency, so the minimum is the Minimum latency set. Where the
device's own latency and a period take more, the status says so: `minimum 25: the device takes
20 ms and the buffer at least 5, more than the 15 set`. A maximum at or below the minimum
reads `fixed`. While a hold raised it, the status says when, why and until when: `latency
128 ms (minimum 40, maximum 500): raised at 12:03:10 after the program was busy for 80 ms;
back to 40 ms within 45 s at 5 ms/s if it doesn't happen again`, or that the graph delivered
nothing for that long. A hold longer than the maximum says so; at return speed 0 it says when
the excess is cut. Crackling means the device was not fed in time. When it happens again
within 10 s, the status says `Dropouts` until 10 s pass without one, and the badge names the
cause, with its numbers, at every Diagnostics level. A single one is counted (Counters) and
logged, not shown. The causes:

- *the graph stops delivering audio*: the flow delivered nothing for a while, and the buffer
  ran empty. The badge gives the longest delay.
- *the device ran dry*: Haywire was busy longer than the latency. The badge gives the hold and
  the latency; raise the Minimum latency to start where the holds need, or, where the
  Maximum latency keeps it fixed, raise that to let the latency follow.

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
- **Maximum latency (ms)** (output) · default `None` — The highest latency a hold of Haywire raises this node's latency to, in milliseconds heard, the device's own included; what would raise it higher is skipped. At or below the device's Minimum latency, 0 included, the latency stays at the minimum and every hold is a dropout. Follows Audio settings until set here; applies at once, and a latency above a lower maximum is cut, with one dropout.
- **Return speed (ms/s)** (output) · default `None` — How fast a raised latency returns to the minimum, in milliseconds a second, once no hold as long came for 30 s: the device plays that much faster meanwhile (5 ms/s: 0.5 %, 9 cents higher). 0: the excess is cut at once after the 30 s, with one dropout. Follows Audio settings until set here; applies at once.
- **Diagnostics** (output) · default `None` — How much the status says. Quiet: the state alone. Warnings: the channels, the rate and the latency, with why it rose, only while dropouts show or a hold raised the latency. Verbose: always. The badge names every dropout's cause at each level. Follows Audio settings until set here.

## Reference

- Ports: `write` (`haybale-audio:type:AUDIO_EXEC`), `stop` (`haywire-core:type:EXEC`), `audio` (`haybale-audio:type:AUDIO`), `next` (`haybale-audio:type:AUDIO_EXEC`), `depth` (`haywire-core:type:INT`), `output.status` (`haywire-core:type:STRING`)
- Settings: `output.device`, `output.status`, `output.counters`, `output.maximum_latency_ms`, `output.return_speed_ms_s`, `output.diagnostics`
