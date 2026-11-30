# Audio Event

Triggered for each audio block a connected audio emitter delivers

Runs its flow once per audio block from the emitter it is wired to.

Connect `Listen` to the audio-callback inlet of an emitter (a device input, a stream
receiver, a file player, a clock). The emitter sends
`{"audio": AudioBlock, "timestamp": float, "block_number": int}`.

Everything wired from `Block Ready` is an audio flow, paced by the emitter's sample rate and block
size. Its execution pins are `AUDIO_EXEC`: `Block Ready`, and the `Write`, `Tick` and `Next` pins of
the audio nodes. A plain `EXEC` outlet does not connect to them, so a control node cannot drive an
audio flow, while an `AUDIO_EXEC` outlet does connect to an `EXEC` inlet, so an audio flow can drive
a control node. That node then runs inside the flow's pass, and its time counts against the block
period. `Start` and `Stop` pins stay plain `EXEC`: the control world starts and stops audio nodes.

Every Audio Event takes every block: a block stream is never pooled (ADR 0097), since a flow
that got only some of the blocks would hear no continuous sound. To share clips between slow
flows, cut the stream into clips (Clip Segmenter) and pool Clip Events.

Outputs:
    block_ready: Control flow when a block arrives
    audio: The block
    timestamp / block_number: Seconds since the emitter started, and the count

## Outlets

- **Listen** · `AUDIO_CALLBACK` — Subscription for emitters that deliver audio blocks
- **Block Ready** · `AUDIO_EXEC` — Signal for sequencing the nodes of an audio flow
- **Audio** · `AUDIO` — A block of audio samples. Never saved with the graph.
- **Timestamp (s)** · `FLOAT` — Decimal number
- **Block Number** · `INT` — Whole number

## Settings

- **Queue Mode** (dispatch) · default `'Block (every block)'` — Block queues every block and back-pressures the emitter. Drop keeps only the newest block, so audio is lost whenever the flow runs behind.
- **Max Queue Size** (dispatch) · default `100` — How many pending blocks to hold. 100 blocks of 256 samples at 48 kHz are about 0.5 s.

## Reference

- Key: `haybale-audio:node:AudioEventNode` · kind: node · class: `AudioEventNode`
- Ports: `listen_callback` (`haybale-audio:type:AUDIO_CALLBACK`), `block_ready` (`haybale-audio:type:AUDIO_EXEC`), `audio` (`haybale-audio:type:AUDIO`), `timestamp` (`haywire-core:type:FLOAT`), `block_number` (`haywire-core:type:INT`)
- Settings: `dispatch.queue_mode`, `dispatch.max_queue_size`
