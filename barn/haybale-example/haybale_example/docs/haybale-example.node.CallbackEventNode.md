# Callback Event

Listens for custom callbacks from other flows

Listens for custom callbacks from other flows.

Config:
    callback_name: Name of the callback to listen for
    delivery: `Every` runs for every callback; `Pooled` shares them with the emitter's other
        pooled listeners, the next free one taking each callback

Outputs:
    triggered: Control flow when callback received
    payload: Data from callback

## Config

- **Custom Name** · `FOLD` — Hides or shows the ports inside it
- **Callback Name** · `STRING` — Text data
- **Thread Mode** · `STRING` — Text data

## Outlets

- **Listen** · `CALLBACK` — Signal for callback execution between nodes
- **Triggered** · `EXEC` — Signal for controlling execution flow between nodes
- **Payload** · `FLOAT` — Decimal number

## Settings

- **Delivery** (delivery) · default `'Every'` — Every runs this flow for every event. Pooled shares the events with the other pooled listeners of the same emitter: the next free one runs each event.

## Reference

- Key: `haybale-example:node:CallbackEventNode` · kind: node · class: `CallbackEventNode`
- Ports: `custom_name` (`haywire-core:type:FOLD`), `custom_callback_name` (`haywire-core:type:STRING`), `thread_mode` (`haywire-core:type:STRING`), `listen_callback` (`haywire-core:type:CALLBACK`), `triggered` (`haywire-core:type:EXEC`), `payload` (`haywire-core:type:FLOAT`)
- Settings: `delivery.mode`
