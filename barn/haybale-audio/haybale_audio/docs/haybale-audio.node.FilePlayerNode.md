# File Player

Plays an audio file as audio blocks, in real time

Reads an audio file from a volume and delivers it to every Audio Event listening.

Delivery is paced at the file's sample rate. The file's own sample rate and channel count are
kept: a node that needs another format converts it (Reblock/Resample).

An MP3 is decoded whole when playback starts and is played from memory, which costs about
200 MB for ten minutes of stereo. WAV, FLAC, OGG and AIFF are read from the file as they play.

Inputs:
    start / stop: Begin or end playback
    path: Audio file to play
    callbacks: Pooled AUDIO_CALLBACK subscriptions from Audio Event nodes

Outputs:
    started / stopped: Control flow after the matching input

## Inlets

- **Start** · `EXEC` — Signal for controlling execution flow between nodes
- **Stop** · `EXEC` — Signal for controlling execution flow between nodes
- **Path** · `FILE_PATH` — Audio file to play
- **Subscribers** · `POOLED` — Connect to an Audio Event node.

## Config

- **Status** · `STRING` — What the player does now: Idle, Playing with the file's channels and rate, Finished, No subscriber, Stopped, or Error. On the card by default; promote it to an outlet to read it in the graph.

## Outlets

- **Started** · `EXEC` — Signal for controlling execution flow between nodes
- **Stopped** · `EXEC` — Signal for controlling execution flow between nodes

## Settings

- **Block Size** (playback) · default `256` — Samples per block. The file's own sample rate and channels are kept.
- **Loop** (playback) · default `False` — Start again at the end of the file instead of stopping.
- **Status** (playback) · default `'Idle'` — What the player does now: Idle, Playing with the file's channels and rate, Finished, No subscriber, Stopped, or Error. On the card by default; promote it to an outlet to read it in the graph.

## Reference

- Ports: `start` (`haywire-core:type:EXEC`), `stop` (`haywire-core:type:EXEC`), `path` (`haywire-core:type:FILE_PATH`), `callbacks` (`haybale-core:type:POOLED`), `started` (`haywire-core:type:EXEC`), `stopped` (`haywire-core:type:EXEC`), `playback.status` (`haywire-core:type:STRING`)
- Settings: `playback.block_size`, `playback.loop`, `playback.status`
