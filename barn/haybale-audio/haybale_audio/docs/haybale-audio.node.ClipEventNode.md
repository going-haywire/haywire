# Clip Event

Triggered for each audio clip a connected clip emitter delivers

Runs its flow once per clip from the emitter it is wired to.

Connect `Listen` to the clip-callback inlet of a clip emitter, such as Clip Segmenter's
`Subscribers`. The emitter sends `{"clip": AudioBlock, "timestamp": float, "clip_number": int}`.

`Clip Ready` is plain control flow: the flow may take as long as it needs, such as a speech
model transcribing the clip, and the emitter's audio flow goes on meanwhile.

Delivery: `Every` runs the flow for every clip. `Pooled` shares the clips with the emitter's
other pooled listeners: the next free one takes each clip, so two pooled flows with a slow
model each work on a clip at once. Queue Mode and Max Queue Size then have no effect; the
emitter's Backlog holds the clips that wait. Two pooled flows run at once only when they share
no control node: flows that share one run one after the other.

Outputs:
    clip_ready: Control flow when a clip arrives
    clip: The clip
    timestamp: Where the clip starts, in seconds since the emitter's first block
    clip_number: The count of clips the emitter has sent

## Outlets

- **Listen** · `CLIP_CALLBACK` — Subscription for emitters that deliver whole audio clips
- **Clip Ready** · `EXEC` — Signal for controlling execution flow between nodes
- **Clip** · `AUDIO_CLIP` — A whole audio clip, such as one utterance, as one block. Never saved with the graph.
- **Timestamp (s)** · `FLOAT` — Decimal number
- **Clip Number** · `INT` — Whole number

## Settings

- **Queue Mode** (dispatch) · default `'Block (every clip)'` — Block queues every clip and holds the emitter back when the queue is full. Drop keeps only the newest clip, so clips are lost whenever the flow runs behind.
- **Max Queue Size** (dispatch) · default `16` — How many clips wait while the flow runs.
- **Delivery** (delivery) · default `'Every'` — Every runs this flow for every event. Pooled shares the events with the other pooled listeners of the same emitter: the next free one runs each event.

## Reference

- Key: `haybale-audio:node:ClipEventNode` · kind: node · class: `ClipEventNode`
- Ports: `listen_callback` (`haybale-audio:type:CLIP_CALLBACK`), `clip_ready` (`haywire-core:type:EXEC`), `clip` (`haybale-audio:type:AUDIO_CLIP`), `timestamp` (`haywire-core:type:FLOAT`), `clip_number` (`haywire-core:type:INT`)
- Settings: `dispatch.queue_mode`, `dispatch.max_queue_size`, `delivery.mode`
