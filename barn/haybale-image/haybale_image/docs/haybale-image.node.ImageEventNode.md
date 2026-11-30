# Image Event

Triggered for each image a connected image emitter delivers

Runs its flow once per image from the emitter it is wired to.

Connect `Listen` to the image-callback inlet of an emitter (a stream receiver, a camera).
The emitter sends `{"image": ImageValue, "timestamp": float, "frame_number": int}`.

Outputs:
    frame_ready: Control flow when an image arrives
    image: The image
    timestamp / frame_number: Seconds since the emitter started, and the count

Delivery: `Every` runs the flow for every image. `Pooled` shares the images with the emitter's
other pooled listeners, the next free one taking each image; Queue Mode and Max Queue Size then
have no effect.

## Outlets

- **Listen** · `IMAGE_CALLBACK` — Subscription for emitters that deliver single images
- **Frame Ready** · `EXEC` — Signal for controlling execution flow between nodes
- **Image** · `IMAGE` — A picture of any channel layout. Pixels are kept as made and converted on demand.
- **Timestamp (s)** · `FLOAT` — Decimal number
- **Frame Number** · `INT` — Whole number

## Settings

- **Queue Mode** (dispatch) · default `'Drop (realtime)'` — Drop keeps only the newest image (live preview). Block queues every image and back-pressures the emitter.
- **Max Queue Size** (dispatch) · default `1` — How many pending images to hold. Drop mode needs 1 to guarantee newest-wins.
- **Delivery** (delivery) · default `'Every'` — Every runs this flow for every event. Pooled shares the events with the other pooled listeners of the same emitter: the next free one runs each event.

## Reference

- Key: `haybale-image:node:ImageEventNode` · kind: node · class: `ImageEventNode`
- Ports: `listen_callback` (`haybale-image:type:IMAGE_CALLBACK`), `frame_ready` (`haywire-core:type:EXEC`), `image` (`haybale-image:type:IMAGE`), `timestamp` (`haywire-core:type:FLOAT`), `frame_number` (`haywire-core:type:INT`)
- Settings: `dispatch.queue_mode`, `dispatch.max_queue_size`, `delivery.mode`
