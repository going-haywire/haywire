# Callback Relay Probe

Test-only: copies a callback inlet's value to its outlet on write, with a suffix.

Copies each value written to `in` onto `out` at once, with `suffix` appended.

An empty `suffix` relays the value unchanged; absence is relayed as absence.
`heard` records every value `in` reported.

## Inlets

- **Callback Signal** · `CALLBACK` — Signal for callback execution between nodes

## Outlets

- **Callback Signal** · `CALLBACK` — Signal for callback execution between nodes

## Reference

- Key: `haybale-testing:node:CallbackRelayProbeNode` · kind: node · class: `CallbackRelayProbeNode`
- Ports: `in` (`haywire-core:type:CALLBACK`), `out` (`haywire-core:type:CALLBACK`)
