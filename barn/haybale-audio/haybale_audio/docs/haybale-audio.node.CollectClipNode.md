# Collect Clip

Gathers the audio blocks of a flow into one clip, sent on Stop

Appends each block to a clip in memory; `Stop` sends the clip and starts a new one.

The first block fixes the clip's channel count and sample rate; a later block that differs
is an error. Blocks past `Max Seconds` are dropped, and the status says so.

```text
Device In → Audio Event → Collect Clip (Add)
Run Button → Tick Event → Collect Clip (Stop) → Done → Clip Player (Start), Clip → Clip
```

Inputs:
    add: Append the block on `audio` (wire it to an Audio Event's Block Ready)
    stop: Send the clip on `clip` and continue on `done`; an empty clip sends nothing
    audio: The block to append
    max_seconds: Longest clip kept

Outputs:
    next: Control flow after a block is appended
    done: Control flow after `stop`, once `clip` holds the clip
    clip: The gathered audio, one block
    seconds: Length of the clip so far

## Inlets

- **Add** · `AUDIO_EXEC` — Signal for sequencing the nodes of an audio flow
- **Stop** · `EXEC` — Signal for controlling execution flow between nodes
- **Audio** · `AUDIO` — Block to append

## Config

- **Max Seconds** · `FLOAT` — Longest clip kept; later blocks are dropped
- **Status** · `STRING` — What the clip holds now: Idle, Collecting with its length, Full with the blocks dropped, Sent with the length sent, or Empty. On the card by default; promote it to an outlet to read it in the graph.

## Outlets

- **Next** · `AUDIO_EXEC` — Signal for sequencing the nodes of an audio flow
- **Done** · `EXEC` — Runs after Stop, once Clip is set
- **Clip** · `AUDIO_CLIP` — The gathered audio
- **Seconds** · `FLOAT` — Length of the clip so far

## Settings

- **Status** (collect) · default `'Idle'` — What the clip holds now: Idle, Collecting with its length, Full with the blocks dropped, Sent with the length sent, or Empty. On the card by default; promote it to an outlet to read it in the graph.

## Reference

- Ports: `add` (`haybale-audio:type:AUDIO_EXEC`), `stop` (`haywire-core:type:EXEC`), `audio` (`haybale-audio:type:AUDIO`), `max_seconds` (`haywire-core:type:FLOAT`), `next` (`haybale-audio:type:AUDIO_EXEC`), `done` (`haywire-core:type:EXEC`), `clip` (`haybale-audio:type:AUDIO_CLIP`), `seconds` (`haywire-core:type:FLOAT`), `collect.status` (`haywire-core:type:STRING`)
- Settings: `collect.status`
