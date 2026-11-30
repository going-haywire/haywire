# Fold Probe

Tests fold minting, lanes and open state

Test-only.

## Inlets

- **Inputs** · `FOLD` — Hides or shows the ports inside it
- **Float** · `FLOAT` — Decimal number
- **Float** · `FLOAT` — Decimal number

## Config

- **Solver** · `FOLD` — How the solver steps through time.
- **Float** · `FLOAT` — Decimal number
- **Advanced** · `FOLD` — Hides or shows the ports inside it
- **Float** · `FLOAT` — Decimal number

## Outlets

- **String** · `STRING` — Text data

## Reference

- Key: `haybale-testing:node:FoldProbeNode` · kind: node · class: `FoldProbeNode`
- Ports: `out` (`haywire-core:type:STRING`), `solver` (`haywire-core:type:FOLD`), `substeps` (`haywire-core:type:FLOAT`), `inputs` (`haywire-core:type:FOLD`), `a` (`haywire-core:type:FLOAT`), `b` (`haywire-core:type:FLOAT`), `advanced` (`haywire-core:type:FOLD`), `epsilon` (`haywire-core:type:FLOAT`)
