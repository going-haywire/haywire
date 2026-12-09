# Device In

Records a sound device's input as audio blocks

Records from an input device and delivers its blocks to every Audio Event listening.

The device is a microphone or an audio interface; the blocks come at the pace of its own clock.
The Device menu lists System default and the devices added in Audio devices, each with the
channels it delivers and its sample rate. The graph saves the name the device has there, so on
another machine it records from the device added there under that name. A graph saved before
devices were added names the sound card itself: it still records from it, and the badge says
to add it in Audio devices.

A badge on the node says when its device does not work now: not plugged in, not added on
this machine, or silent (open, but it delivers no audio for 2 s). A silent device is revived
by itself, again and again at longer intervals while it stays silent, and Audio devices offers
*Revive*; the badge says while it is reviving, and why a revive failed. It follows the device
while the graph is open, running or not.

Several Device Ins on one device, in one graph or in several, share the device: each records
its own channels at its own rate and block size. When the last one stops, the device stops
recording at once but stays open for the Grace period (a setting of Audio), so a graph started
again records at once.

A device that goes away, or is not plugged in when the graph starts, does not stop the run:
the status says what it waits for, and recording carries on once the device is back.

On Linux the devices are reached through PipeWire's JACK layer (pipewire-jack): a device
plugged in is listed at once, without a refresh, and every device runs at PipeWire's sample
rate. A Sample Rate other than the device's is converted.

Channels picks what to record: a number records that many from the first (`2` is channels 1
and 2), and a range or a list names others, counted from 1 (`4-8`, `1,3`). The status then says
`ch 4–8 of 8`.

The status shows what is recorded: `Listening · 2 ch · 48 kHz · 5 ms`, with the channels, the
sample rate and the device's input latency. How much of it shows is *Diagnostics*, which
follows Audio settings until set here: *Warnings* (the default) shows `Listening` alone while
all is well and the numbers while input is lost, *Quiet* the state alone, *Verbose* the numbers
always. When input is lost again within 10 s, it says `Dropouts` until 10 s pass without
loss, and the badge names the cause and what to change, at every Diagnostics level. A single
loss is counted (Counters) and logged, not shown. The causes:

- *the graph can't keep up*: the flow ran behind the device for more than half a second.
  Make the graph lighter.
- *Haywire was busy*: the device lost or skipped input while the program was busy. There is
  no setting for it.

While its device is silent the status says `Reviving the device`, or `Not working` when the
revive failed. Audio devices shows the counts of each device. The Counters setting holds
the node's own counts as `lost=0 overflow=0 missed_ms=0 callback=C`, the last saying which
callbacks record: C ones, which keep recording while Haywire is busy, or Python ones, through
JACK or where the C library has no build. Promote it to config to show it on the card, or to
an outlet to read it in the graph.

Wired to a Device Out, the two devices run on two clocks that differ slightly; Device Out
absorbs the difference.

Inputs:
    start / stop: Begin or end recording
    callbacks: Pooled AUDIO_CALLBACK subscriptions from Audio Event nodes

Outputs:
    started / stopped: Control flow after the matching input

## Inlets

- **Start** · `EXEC` — Signal for controlling execution flow between nodes
- **Stop** · `EXEC` — Signal for controlling execution flow between nodes
- **Subscribers** · `POOLED` — Connect to an Audio Event node.

## Config

- **Status** · `STRING` — What the node does now, with one state word first: Listening or Playing, Dropouts, Waiting for the device, Reviving the device, Not working, Stopped, Error. On the card by default; promote it to an outlet to read it in the graph.

## Outlets

- **Started** · `EXEC` — Signal for controlling execution flow between nodes
- **Stopped** · `EXEC` — Signal for controlling execution flow between nodes

## Settings

- **Device** (recording) · default `'System default'` — Input device to record from: System default, or a device added in Audio devices, with the channels it delivers and its sample rate. The graph saves the device's name, so it finds the device on another machine once it is added there. On Linux the list is always current. On macOS and Windows the refresh button reads the devices again, for one plugged in since the studio started; it works only while no audio node of the studio is running.
- **Channels** (recording) · default `'All device channels'` — Channels to record. A number records that many from the first: 2 is channels 1 and 2. Type a range or a list for others, counted from 1: 4-8, or 1,3. A count above the device's records all of them; channels it doesn't have are an error.
- **Sample Rate** (recording) · default `'Device default'` — Samples per second. The device's own rate needs no conversion; another is converted from it. On Linux every device runs at PipeWire's rate.
- **Block Size** (recording) · default `256` — Samples per block, whatever the device delivers at once. 256 at 48 kHz is a block every 5.3 ms.
- **Status** (recording) · default `'Idle'` — What the node does now, with one state word first: Listening or Playing, Dropouts, Waiting for the device, Reviving the device, Not working, Stopped, Error. On the card by default; promote it to an outlet to read it in the graph.
- **Counters** (recording) · default `''` — What the recording lost since it started, as name=count pairs: lost=0 overflow=0 missed_ms=0 callback=C. lost: blocks dropped because the graph ran behind; overflow: the times the device lost input while Haywire was busy; missed_ms: the input it skipped by its own clock, or that Haywire held up longer than the C callback's 2 s; callback: C where haywire-audiocore's callbacks record, Python otherwise (JACK, or PortAudio's blocking stream where the C library has no build). Promote it to config to show it on the card, or to an outlet to read it in the graph.
- **Diagnostics** (recording) · default `None` — How much the status says. Quiet: the state alone. Warnings: the channels, the rate and the device's latency only while dropouts show. Verbose: always. The badge names every dropout's cause at each level. Follows Audio settings until set here.

## Reference

- Ports: `start` (`haywire-core:type:EXEC`), `stop` (`haywire-core:type:EXEC`), `callbacks` (`haybale-core:type:POOLED`), `started` (`haywire-core:type:EXEC`), `stopped` (`haywire-core:type:EXEC`), `recording.status` (`haywire-core:type:STRING`)
- Settings: `recording.device`, `recording.channels`, `recording.sample_rate`, `recording.block_size`, `recording.status`, `recording.counters`, `recording.diagnostics`
