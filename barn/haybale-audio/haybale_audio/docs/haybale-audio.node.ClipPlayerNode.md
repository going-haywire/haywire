# Clip Player

Plays an audio clip as audio blocks, in real time

Plays an audio clip as blocks, paced at its sample rate, to every Audio Event listening.

The clip, such as a spoken sentence, is cut into blocks. Its own sample rate and channel count
are kept: Device Out and the Audio Mixer convert it, and Resample does for any other node.

`On Finish` runs the Tick Events wired to it when a clip has played to its end (with
`Keep Running`, when its silence begins); a Stop runs none. Wire it to a Clip Queue's Pop to
play queued clips one after another.

A Start while a clip plays switches to the clip now on `Clip`, from its first block and without a
gap. A new value on `Clip` alone changes nothing until the next Start.

`Keep Running` sends silent blocks after the clip until Stop. Turn it on when the player feeds an
Audio Mixer: otherwise each clip's end counts as a stall in the mixer's status, and each clip
starts only once the mixer's prefill is queued again.

Inputs:
    start / stop: Begin playing the clip on `clip`, or end playback
    clip: The audio clip to play
    callbacks: Pooled AUDIO_CALLBACK subscriptions from Audio Event nodes
    finish_callbacks: Pooled CALLBACK subscriptions from the Tick Events to run at a clip's end

Outputs:
    started / stopped: Control flow after the matching input

## Inlets

- **Start** · `EXEC` — Signal for controlling execution flow between nodes
- **Stop** · `EXEC` — Signal for controlling execution flow between nodes
- **Clip** · `AUDIO_CLIP` — Audio clip to play
- **Subscribers** · `POOLED` — Connect to an Audio Event node.
- **On Finish** · `POOLED` — Tick Event Listen outlets whose flows run when a clip has played to its end

## Config

- **Status** · `STRING` — Text data

## Outlets

- **Started** · `EXEC` — Signal for controlling execution flow between nodes
- **Stopped** · `EXEC` — Signal for controlling execution flow between nodes

## Settings

- **Block Size** (playback) · default `256` — Samples per block. The clip's own sample rate and channels are kept.
- **Loop** (playback) · default `False` — Start again at the end of the clip instead of stopping.
- **Keep Running** (playback) · default `False` — After the clip, send silent blocks until Stop instead of stopping. For a player wired to an Audio Mixer: the mixer sees one source that never ends, so a clip's end is no stall.

## Reference

- Key: `haybale-audio:node:ClipPlayerNode` · kind: node · class: `ClipPlayerNode`
- Ports: `start` (`haywire-core:type:EXEC`), `stop` (`haywire-core:type:EXEC`), `clip` (`haybale-audio:type:AUDIO_CLIP`), `callbacks` (`haybale-core:type:POOLED`), `finish_callbacks` (`haybale-core:type:POOLED`), `status` (`haywire-core:type:STRING`), `started` (`haywire-core:type:EXEC`), `stopped` (`haywire-core:type:EXEC`)
- Settings: `playback.block_size`, `playback.loop`, `playback.keep_running`
