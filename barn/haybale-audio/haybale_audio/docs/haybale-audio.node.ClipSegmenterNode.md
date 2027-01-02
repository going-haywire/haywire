# Clip Segmenter

Cuts a live audio flow into clips at the pauses, such as one clip per sentence

Listens to an audio flow and sends each stretch of sound, such as a sentence, as a clip.

The clip keeps the flow's sample rate and channels; Transcribe converts it for its model.

A block is loud when its level (RMS) is above `Threshold`. The first loud block opens a
segment, together with the `Pre-roll` before it, so a quiet first sound is kept. A pause
of `Hang-over` ends the segment; its first `Post-roll` stays in the clip, so a soft ending
is kept, and the rest is left out. Sound shorter than `Min Seconds` (a click, a cough) is
discarded; a segment that reaches `Max Seconds` is sent at once and the next loud
block opens a new one. `Cut` ends the open segment at once, as a pause would. The status
shows the level, which helps to set the threshold.

The clip goes to every Clip Event listening on `Subscribers` and arrives in a flow of its
own, so a slow step, such as a speech model, runs outside the audio flow:

```text
Device In → Audio Event → Clip Segmenter (Add)
Clip Segmenter (Subscribers) ← Clip Event → Clip Ready → Transcribe → Print
```

The Clip Event's `Clip` is the clip, its `Timestamp` the start of the sound in seconds since
the segmenter's first block, and its `Clip Number` the count of clips sent. Clip Events set to
Pooled share the clips, the next free one taking each; `Backlog` holds the clips that wait
while every pooled one is busy.

The audio flow waits only when a Clip Event's queue is full: with the default Queue Mode
(Block), a flow that falls 16 clips behind makes the segmenter wait up to 5 s, and the audio
flow with it. For a slow step, set its Clip Event to Drop, or to Pooled: the Backlog's default
(Drop oldest) never waits.

Inputs:
    add: Feed the block on `audio` (wire it to an Audio Event's Block Ready)
    cut: End the open segment now and send it
    audio: The block
    callbacks: Pooled CLIP_CALLBACK subscriptions from the Clip Event nodes that get the clips

Outputs:
    next: Control flow after the block is taken

## Inlets

- **Add** · `AUDIO_EXEC` — Listens to the block on Audio; wire an Audio Event's Block Ready
- **Cut** · `EXEC` — End the open segment now and send it
- **Audio** · `AUDIO` — Block to listen to
- **Subscribers** · `POOLED` — Connect the Listen outlet of each Clip Event that gets the clips

## Config

- **Status** · `STRING` — What the segmenter hears now: Listening or Speaking, the level, and the clips sent and discarded. The level helps to set the Threshold. On the card by default; promote it to an outlet to read it in the graph.

## Outlets

- **Next** · `AUDIO_EXEC` — Fires after each block Add took

## Settings

- **Threshold** (segmenting) · default `0.01` — Level (RMS) above which a block counts as sound. The status shows the level.
- **Hang-over (ms)** (segmenting) · default `500` — Pause that ends a clip.
- **Pre-roll (ms)** (segmenting) · default `200` — Audio kept from before the first loud block, so a soft start is not cut off.
- **Post-roll (ms)** (segmenting) · default `100` — Audio kept from the pause that ends the clip, so a soft ending is not cut off. At most the Hang-over.
- **Min Seconds** (segmenting) · default `0.3` — Shortest sound sent, pre-roll and post-roll left out; shorter is discarded.
- **Max Seconds** (segmenting) · default `30.0` — Longest clip; a longer one is cut there and the sound goes on in the next.
- **Status** (segmenting) · default `'Idle'` — What the segmenter hears now: Listening or Speaking, the level, and the clips sent and discarded. The level helps to set the Threshold. On the card by default; promote it to an outlet to read it in the graph.
- **Backlog Size** (backlog) · default `16` — How many events wait while every pooled listener is busy.
- **When Full** (backlog) · default `'Drop oldest'` — Drop oldest makes room by losing the oldest waiting event. Wait holds the emitter up to 5 s for room, then loses the new event.

## Reference

- Ports: `add` (`haybale-audio:type:AUDIO_EXEC`), `cut` (`haywire-core:type:EXEC`), `audio` (`haybale-audio:type:AUDIO`), `callbacks` (`haybale-core:type:POOLED`), `next` (`haybale-audio:type:AUDIO_EXEC`), `segmenting.status` (`haywire-core:type:STRING`)
- Settings: `segmenting.threshold`, `segmenting.hangover_ms`, `segmenting.preroll_ms`, `segmenting.postroll_ms`, `segmenting.min_seconds`, `segmenting.max_seconds`, `segmenting.status`, `backlog.size`, `backlog.full`
