# Audio Callback

Subscription for emitters that deliver audio blocks

Subscription value: the callback name a listener registers under.

A `BaseType` on `CallbackWire`, independent of the core `CALLBACK` and of every other callback
type: only an emitter whose pooled inlet is `POOLED[AUDIO_CALLBACK]` connects to an
Audio Event node.

The emitter's payload for each block:
`{"audio": AudioBlock, "timestamp": float, "block_number": int}`.

Attributes:
    name: Callback event name used for dispatch routing.

## Reference

- Key: `haybale-audio:type:AUDIO_CALLBACK` · kind: type · class: `AUDIO_CALLBACK`
- wire_type: `haywire-core:wire:CallbackWire`
- color: `#4ab0d9`
