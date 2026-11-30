# Callback Signal

Signal for callback execution between nodes

Callback signal: the name a listener subscribes under.

It travels like a `STRING`, has no widget, and a port stores it only when its
node set it. An absent value means no subscription: an emitter's pool drops it.

## Reference

- Key: `haywire-core:type:CALLBACK` · kind: type · class: `CALLBACK`
- wire_type: `haywire-core:wire:CallbackWire`
- color: `#ff3c00`
