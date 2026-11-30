# Record Event Probe

Test event node whose subscription is a dataclass callback value

Test-only event node publishing a `TEST_RECORD_CALLBACK` subscription named after itself.

## Outlets

- **Listen** · `TEST_RECORD_CALLBACK` — Test callback subscription carried as a dataclass
- **Triggered** · `EXEC` — Signal for controlling execution flow between nodes

## Settings

- **Delivery** (delivery) · default `'Every'` — Every runs this flow for every event. Pooled shares the events with the other pooled listeners of the same emitter: the next free one runs each event.

## Reference

- Key: `haybale-testing:node:RecordEventProbeNode` · kind: node · class: `RecordEventProbeNode`
- Ports: `subscription` (`haybale-testing:type:TEST_RECORD_CALLBACK`), `triggered` (`haywire-core:type:EXEC`)
- Settings: `delivery.mode`
