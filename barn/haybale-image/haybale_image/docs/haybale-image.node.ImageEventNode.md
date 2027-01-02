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

- **Listen** · `IMAGE_CALLBACK` — Connect to the image-callback inlet of an emitter, such as a camera
- **Frame Ready** · `EXEC` — Fires for each image that arrives
- **Image** · `IMAGE` — The image the emitter sent
- **Timestamp (s)** · `FLOAT` — Seconds since the emitter started; 0 when it sends none
- **Frame Number** · `INT` — The image's count from the emitter; 0 when it sends none

## Settings

- **Queue Mode** (dispatch) · default `'Drop (realtime)'` — Drop keeps only the newest image (live preview). Block queues every image and back-pressures the emitter.
- **Max Queue Size** (dispatch) · default `1` — How many pending images to hold. Drop mode needs 1 to guarantee newest-wins.
- **Delivery** (delivery) · default `'Every'` — Every runs this flow for every event. Pooled shares the events with the other pooled listeners of the same emitter: the next free one runs each event.

## Reference

- Ports: `listen_callback` (`haybale-image:type:IMAGE_CALLBACK`), `frame_ready` (`haywire-core:type:EXEC`), `image` (`haybale-image:type:IMAGE`), `timestamp` (`haywire-core:type:FLOAT`), `frame_number` (`haywire-core:type:INT`)
- Settings: `dispatch.queue_mode`, `dispatch.max_queue_size`, `delivery.mode`
