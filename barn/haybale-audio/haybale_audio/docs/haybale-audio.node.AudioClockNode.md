# Audio Clock

Emits a silent audio block at a steady rate

Emits one silent single-channel block per period to every Audio Event listening.

The blocks carry no sound: the clock is a metronome, and the Audio Event it feeds runs its flow
once per beat.

`Sample Rate` and `Block Size` set the period. 256 samples at 48 kHz is a block every 5.3 ms;
smaller blocks lower the delay and raise the number of events per second.

Use cases:

- Pace a mixer. Wire the clock to an Audio Event and that event to an Audio Mixer, with
  `Block Ready` going to `Tick`. The mixer then makes one block per beat,
  in the clock's sample rate and block size, whatever the rates and block sizes of its inputs.
- Keep an output fed. The mixer makes a block on every beat, silent while no input plays, so a
  Device Out behind it gets a steady stream and never waits for a source to start.
- Give a flow a steady beat. A flow that makes its own sound, or a test signal, can hang on
  the clock's Audio Event.

A single source straight into a Device Out or a Recorder needs no clock: the File Player and
every other source paces itself.

Inputs:
    start / stop: Begin or end the ticks
    callbacks: Pooled AUDIO_CALLBACK subscriptions from Audio Event nodes

Outputs:
    started / stopped: Control flow after the matching input

## Inlets

- **Start** · `EXEC` — Signal for controlling execution flow between nodes
- **Stop** · `EXEC` — Signal for controlling execution flow between nodes
- **Subscribers** · `POOLED` — Connect to an Audio Event node.

## Config

- **Status** · `STRING` — What the clock does now: Idle, Running with the length of its blocks, No subscriber, Stopped, or Error. On the card by default; promote it to an outlet to read it in the graph.

## Outlets

- **Started** · `EXEC` — Signal for controlling execution flow between nodes
- **Stopped** · `EXEC` — Signal for controlling execution flow between nodes

## Settings

- **Sample Rate** (clock) · default `48000` — Samples per second of the blocks.
- **Block Size** (clock) · default `256` — Samples per block. 256 at 48 kHz is a block every 5.3 ms.
- **Status** (clock) · default `'Idle'` — What the clock does now: Idle, Running with the length of its blocks, No subscriber, Stopped, or Error. On the card by default; promote it to an outlet to read it in the graph.

## Reference

- Ports: `start` (`haywire-core:type:EXEC`), `stop` (`haywire-core:type:EXEC`), `callbacks` (`haybale-core:type:POOLED`), `started` (`haywire-core:type:EXEC`), `stopped` (`haywire-core:type:EXEC`), `clock.status` (`haywire-core:type:STRING`)
- Settings: `clock.sample_rate`, `clock.block_size`, `clock.status`
