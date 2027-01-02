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

- **Listen** · `CALLBACK` — Connect to the Trigger inlet of a Tick Emit or a Run Button
- **Execute** · `EXEC` — Fires on each trigger from the emitter
- **Delta Time** · `FLOAT` — Seconds since the emitter's previous trigger; 0.016 when it sends none

## Settings

- **Delivery** (delivery) · default `'Every'` — Every runs this flow for every event. Pooled shares the events with the other pooled listeners of the same emitter: the next free one runs each event.

## Reference

- Ports: `listen_callback` (`haywire-core:type:CALLBACK`), `exec` (`haywire-core:type:EXEC`), `delta_time` (`haywire-core:type:FLOAT`)
- Settings: `delivery.mode`
