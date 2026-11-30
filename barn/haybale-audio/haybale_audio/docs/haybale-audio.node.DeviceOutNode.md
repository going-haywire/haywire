# Device Out

Plays audio blocks on a sound device

Plays each block on an output device.

The first block opens the device at its own sample rate;
blocks are converted to it, and a mono block plays on both speakers of a stereo device.

The Device menu lists System default and the devices added in Audio devices. The graph saves
the name the device has there, so on another machine it plays on the device added there under
that name. A graph saved before devices were added names the sound card itself: it still plays
on it, and the badge says to add it in Audio devices.

A badge on the node says when its device does not work now: not plugged in, or not added on
this machine. It follows the device while the graph is open, running or not.

Playback starts once the prefill is queued and restarts after a stall. A producer clock that
differs slightly from the device clock is absorbed by adjusting the conversion ratio.

Crackling means the computer was too busy to feed the device in time. The status shows the
queue in ms and the device's period, the frames it takes at once, as measured, then two counters:
`stalls` are times the flow did not deliver blocks fast enough (raise Prefill), `late` are times
the sound device ran dry because the program was busy longer than the Device Buffer (raise it).

The device takes a whole period at once, so the queue and the Device Buffer must hold one period
and about 20 ms of the flow's jitter, or playback stalls on every period; the status then ends in
`raise Prefill`. On Linux the Device Buffer is at least two of PipeWire's periods, which holds it.

A device that takes no audio for 2 s, or goes away, stops playback with an error on the status
that says what to try. On Linux a device plugged in is listed at once, without a refresh.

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

- **Status** · `STRING` — Text data

## Outlets

- **Next** · `AUDIO_EXEC` — Signal for sequencing the nodes of an audio flow
- **Depth** · `INT` — Whole number

## Settings

- **Device** (output) · default `'System default'` — Output device to play on: System default, or a device added in Audio devices, with its channels and sample rate. The graph saves the device's name, so it finds the device on another machine once it is added there. On Linux the list is always current. On macOS and Windows the refresh button reads the devices again, for one plugged in since the studio started; it works only while no audio node of the studio is running.
- **Device Buffer (ms)** (output) · default `300` — Audio the sound device holds ahead. It keeps playing when the program is busy for less than this, for example while a large graph loads, and delays the sound as much; 0 uses the device's default. On Linux it is at least two of PipeWire's periods: 43 ms at 1024 frames and 48 kHz.
- **Prefill** (output) · default `8` — Blocks queued before playback starts and kept queued. More blocks ride out longer stalls of the flow, with more delay. With the device's buffer they must hold one device period and about 20 ms more; the status says when they don't.

## Reference

- Key: `haybale-audio:node:DeviceOutNode` · kind: node · class: `DeviceOutNode`
- Ports: `write` (`haybale-audio:type:AUDIO_EXEC`), `stop` (`haywire-core:type:EXEC`), `audio` (`haybale-audio:type:AUDIO`), `status` (`haywire-core:type:STRING`), `next` (`haybale-audio:type:AUDIO_EXEC`), `depth` (`haywire-core:type:INT`)
- Settings: `output.device`, `output.buffer_ms`, `output.prefill`
