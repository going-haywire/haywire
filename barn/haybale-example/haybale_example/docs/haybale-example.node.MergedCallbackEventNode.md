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

- **Callback Count** · `INT` — Whole number

## Outlets

- **Listener 1** · `CALLBACK` — Signal for callback execution between nodes
- **Triggered** · `EXEC` — Signal for controlling execution flow between nodes
- **Payload 1** · `FLOAT` — Decimal number

## Settings

- **Delivery** (delivery) · default `'Every'` — Every runs this flow for every event. Pooled shares the events with the other pooled listeners of the same emitter: the next free one runs each event.

## Reference

- Key: `haybale-example:node:MergedCallbackEventNode` · kind: node · class: `MergedCallbackEventNode`
- Ports: `custom_callback_count` (`haywire-core:type:INT`), `listen_callback_1` (`haywire-core:type:CALLBACK`), `triggered` (`haywire-core:type:EXEC`), `payload_1` (`haywire-core:type:FLOAT`)
- Settings: `delivery.mode`
