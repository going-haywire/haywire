# Resample

Converts audio blocks to another sample rate and delivers them to Audio Event nodes

Converts each block that reaches `Write` to `Sample Rate`.

The converted block goes to every Audio Event listening. The filter keeps its state between
blocks, so the joins are seamless. The first block after a start or a format change can come
out shorter or not at all while the filter fills.

Block sizes change with the rate (a 441-sample block at 44.1 kHz gives about 480 at 48 kHz); put a
Reblock after it where a fixed size is needed.

Use cases:

- Feed a model that wants one rate. Speech-to-text models usually take 16 kHz mono: resample
  to 16000, then a Mix to Mono, then a Reblock to the model's block size.
- Record or send at a set rate. A Recorder writes, and an OMT send transmits, the rate of the
  blocks it gets. Resample in front when the file or the receiver expects another one, for
  example a 44.1 kHz MP3 played into a 48 kHz show.
- Match sources before a node that does not convert. A Merge Channels node needs blocks of one
  sample rate; resample the odd one out first.

```text
File Player → Audio Event → Resample (16000) → Audio Event → Mix to Mono → …
```

An Audio Mixer and a Device Out convert to their own rate themselves, and they also follow a source
whose clock runs slightly fast or slow, so neither needs a Resample in front. Resample uses a
fixed ratio and does not do that.

Inputs:
    write: Convert the block on `audio`
    audio: The block to convert
    callbacks: Pooled AUDIO_CALLBACK subscriptions from Audio Event nodes

Outputs:
    next: Control flow after the block is taken in

## Inlets

- **Write** · `AUDIO_EXEC` — Converts the block on Audio to Sample Rate and sends it on
- **Audio** · `AUDIO` — Block to convert
- **Subscribers** · `POOLED` — Connect the Listen outlet of each Audio Event that gets the new blocks

## Config

- **Status** · `STRING` — The rate it converts from and to. On the card by default; promote it to an outlet to read it in the graph.

## Outlets

- **Next** · `AUDIO_EXEC` — Fires after each block Write took

## Settings

- **Sample Rate** (resample) · default `48000` — Samples per second of the delivered blocks.
- **Quality** (resample) · default `'Fast'` — Fast costs about 0.25% of real time for stereo and is clean for speech and music.
- **Status** (resample) · default `'Idle'` — The rate it converts from and to. On the card by default; promote it to an outlet to read it in the graph.

## Reference

- Ports: `write` (`haybale-audio:type:AUDIO_EXEC`), `audio` (`haybale-audio:type:AUDIO`), `callbacks` (`haybale-core:type:POOLED`), `next` (`haybale-audio:type:AUDIO_EXEC`), `resample.status` (`haywire-core:type:STRING`)
- Settings: `resample.target_rate`, `resample.quality`, `resample.status`
