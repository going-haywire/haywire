# Callback Emit

Emits a callback to trigger event nodes in other flows

Emits a callback to trigger event nodes in other flows.

Inputs:
    execute: Control flow in
    callback_name: Name of callback to emit
    payload: Data to send with callback

Outputs:
    exec: Control flow out

Listeners set to Pooled share each emit; Backlog Size emits wait while all are busy.

## Inlets

- **Execute** · `EXEC` — Signal for controlling execution flow between nodes
- **Sequential** · `BOOL` — Sequential Mode - if multiple callbacks, emit in sequence
- **Payload** · `FLOAT` — Decimal number
- **Trigger** · `POOLED` — Multi-source aggregation

## Config

- **Custom Name** · `FOLD` — Hides or shows the ports inside it
- **Callback Name** · `STRING` — Text data

## Outlets

- **Then** · `EXEC` — Signal for controlling execution flow between nodes

## Settings

- **Backlog Size** (backlog) · default `16` — How many events wait while every pooled listener is busy.
- **When Full** (backlog) · default `'Drop oldest'` — Drop oldest makes room by losing the oldest waiting event. Wait holds the emitter up to 5 s for room, then loses the new event.

## Reference

- Key: `haybale-example:node:CallbackEmitNode` · kind: node · class: `CallbackEmitNode`
- Ports: `execute` (`haywire-core:type:EXEC`), `custom_name` (`haywire-core:type:FOLD`), `custom_callback_name` (`haywire-core:type:STRING`), `sequential_mode` (`haywire-core:type:BOOL`), `payload` (`haywire-core:type:FLOAT`), `edge_callback` (`haybale-core:type:POOLED`), `exec` (`haywire-core:type:EXEC`)
- Settings: `backlog.size`, `backlog.full`
