# Image Callback

Subscription for emitters that deliver single images

Subscription value: the callback name a listener registers under.

A `BaseType` on `CallbackWire`, deliberately not a subclass of the core `CALLBACK`
(or of any other callback type): only an emitter whose pooled inlet is
`POOLED[IMAGE_CALLBACK]` connects to an Image Event node.

The emitter's payload for each image:
`{"image": ImageValue, "timestamp": float, "frame_number": int}`.

Attributes:
    name: Callback event name used for dispatch routing.

## Reference

- Key: `haybale-image:type:IMAGE_CALLBACK` · kind: type · class: `IMAGE_CALLBACK`
- wire_type: `haywire-core:wire:CallbackWire`
- color: `#3f8fd2`
