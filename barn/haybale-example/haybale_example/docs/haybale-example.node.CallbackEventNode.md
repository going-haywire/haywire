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

- **Custom Name** · `FOLD` — Open to listen for a callback name instead of through Listen
- **Callback Name** · `STRING` — Name of the callbacks to listen for while Custom Name is open
- **Thread Mode** · `STRING` — Has no effect: the node does not read it

## Outlets

- **Listen** · `CALLBACK` — Connect to the Trigger inlet of a Callback Emit
- **Triggered** · `EXEC` — Fires for each callback received
- **Payload** · `FLOAT` — The callback's payload as sent; Callback Emit sends {value: Payload}

## Settings

- **Delivery** (delivery) · default `'Every'` — Every runs this flow for every event. Pooled shares the events with the other pooled listeners of the same emitter: the next free one runs each event.

## Reference

- Ports: `custom_name` (`haywire-core:type:FOLD`), `custom_callback_name` (`haywire-core:type:STRING`), `thread_mode` (`haywire-core:type:STRING`), `listen_callback` (`haywire-core:type:CALLBACK`), `triggered` (`haywire-core:type:EXEC`), `payload` (`haywire-core:type:FLOAT`)
- Settings: `delivery.mode`
