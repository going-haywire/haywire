# Reorder Probe

Tests user-driven port ordering

Test-only.

Static inlets `a`, `b`, `c` and outlet `out`, plus the dynamic inlets
`dyn_a`, `dyn_b`, `dyn_c` that `rebuild()` re-adds through `rejig()`.

## Inlets

- **Float** · `FLOAT` — Decimal number
- **Float** · `FLOAT` — Decimal number
- **Float** · `FLOAT` — Decimal number
- **Float** · `FLOAT` — Decimal number
- **Float** · `FLOAT` — Decimal number
- **Float** · `FLOAT` — Decimal number

## Outlets

- **String** · `STRING` — Text data

## Reference

- Key: `haybale-testing:node:ReorderProbeNode` · kind: node · class: `ReorderProbeNode`
- Ports: `a` (`haywire-core:type:FLOAT`), `b` (`haywire-core:type:FLOAT`), `c` (`haywire-core:type:FLOAT`), `out` (`haywire-core:type:STRING`), `dyn_a` (`haywire-core:type:FLOAT`), `dyn_b` (`haywire-core:type:FLOAT`), `dyn_c` (`haywire-core:type:FLOAT`)
