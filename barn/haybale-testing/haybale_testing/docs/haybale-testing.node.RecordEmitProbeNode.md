# Record Emit Probe

Test control node emitting to every dataclass subscription in its pool

Test-only emitter collecting `TEST_RECORD_CALLBACK` subscriptions in a pooled inlet.

One emit reaches every subscription, so pooled Record Event Probes share it. The payload
is `{"weights": {name: weight}}`, each listener's weight under its name.

## Inlets

- **Execute** · `EXEC` — Signal for controlling execution flow between nodes
- **Trigger** · `POOLED` — Multi-source aggregation

## Outlets

- **Then** · `EXEC` — Signal for controlling execution flow between nodes

## Settings

- **Backlog Size** (backlog) · default `16` — How many events wait while every pooled listener is busy.
- **When Full** (backlog) · default `'Drop oldest'` — Drop oldest makes room by losing the oldest waiting event. Wait holds the emitter up to 5 s for room, then loses the new event.

## Reference

- Key: `haybale-testing:node:RecordEmitProbeNode` · kind: node · class: `RecordEmitProbeNode`
- Ports: `execute` (`haywire-core:type:EXEC`), `subscriptions` (`haybale-core:type:POOLED`), `exec` (`haywire-core:type:EXEC`)
- Settings: `backlog.size`, `backlog.full`
