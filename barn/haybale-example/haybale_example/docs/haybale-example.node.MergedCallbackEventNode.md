# Merged Callback Event

Listens for a specified number of callbacks from other flows

Listens for a specified number of callbacks from other flows.

Config:
    callback_name: Name of the callback to listen for

Outputs:
    triggered: Control flow when callback received
    payload: Data from callback

Delivery: `Every` runs for every callback; `Pooled` shares them with the emitter's other
pooled listeners, the next free one taking each callback.

## Config

- **Callback Count** · `INT` — How many Listener and Payload pairs the node has, at least 1

## Outlets

- **Listener 1** · `CALLBACK` — Connect to the Trigger inlet of an emitter, as listener 1
- **Triggered** · `EXEC` — Fires for each callback received
- **Payload 1** · `FLOAT` — Not written by the node, which keeps each payload in its cache

## Settings

- **Delivery** (delivery) · default `'Every'` — Every runs this flow for every event. Pooled shares the events with the other pooled listeners of the same emitter: the next free one runs each event.

## Reference

- Ports: `custom_callback_count` (`haywire-core:type:INT`), `listen_callback_1` (`haywire-core:type:CALLBACK`), `triggered` (`haywire-core:type:EXEC`), `payload_1` (`haywire-core:type:FLOAT`)
- Settings: `delivery.mode`
