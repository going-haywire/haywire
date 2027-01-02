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

- **Execute** · `EXEC` — Emits the callback with Payload, then fires Then
- **Sequential** · `BOOL` — Emit to one Trigger edge per run, in turn, instead of to all
- **Payload** · `FLOAT` — Number sent with the callback, under the key value
- **Trigger** · `POOLED` — Connect the Listen outlet of each Callback Event to run

## Config

- **Custom Name** · `FOLD` — Open to emit to a callback name instead of the Trigger edges
- **Callback Name** · `STRING` — Name to emit to while Custom Name is open

## Outlets

- **Then** · `EXEC` — Fires once the callback is emitted

## Settings

- **Backlog Size** (backlog) · default `16` — How many events wait while every pooled listener is busy.
- **When Full** (backlog) · default `'Drop oldest'` — Drop oldest makes room by losing the oldest waiting event. Wait holds the emitter up to 5 s for room, then loses the new event.

## Reference

- Ports: `execute` (`haywire-core:type:EXEC`), `custom_name` (`haywire-core:type:FOLD`), `custom_callback_name` (`haywire-core:type:STRING`), `sequential_mode` (`haywire-core:type:BOOL`), `payload` (`haywire-core:type:FLOAT`), `edge_callback` (`haybale-core:type:POOLED`), `exec` (`haywire-core:type:EXEC`)
- Settings: `backlog.size`, `backlog.full`
