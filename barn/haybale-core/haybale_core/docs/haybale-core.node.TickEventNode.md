# Tick Event

Triggered by a connected emitter (Tick Emit, Run Button)

Runs its flow each time a connected emitter triggers it.

Connect the `Listen` outlet to the `Trigger` inlet of a Tick Emit (periodic
ticks) or a Run Button (one trigger per press).

Delivery: `Every` runs the flow for every trigger. `Pooled` shares the triggers
with the emitter's other pooled listeners: the next free one runs each trigger,
and the emitter's Backlog holds them while all are busy.

Outputs:
    exec: Control flow
    delta_time: Time since the emitter's previous trigger (seconds)

## Outlets

- **Listen** · `CALLBACK` — Signal for callback execution between nodes
- **Execute** · `EXEC` — Signal for controlling execution flow between nodes
- **Delta Time** · `FLOAT` — Decimal number

## Settings

- **Delivery** (delivery) · default `'Every'` — Every runs this flow for every event. Pooled shares the events with the other pooled listeners of the same emitter: the next free one runs each event.

## Reference

- Key: `haybale-core:node:TickEventNode` · kind: node · class: `TickEventNode`
- Ports: `listen_callback` (`haywire-core:type:CALLBACK`), `exec` (`haywire-core:type:EXEC`), `delta_time` (`haywire-core:type:FLOAT`)
- Settings: `delivery.mode`
