# Swinglet Pass Probe

Test-only: a data node whose float swinglet records each run and writes ten times it.

Data node with a float swinglet `s`. Each run records `s` in `seen`, then writes `s * 10` to it.

## Swinglets

- **Float** · `FLOAT` — Decimal number

## Reference

- Key: `haybale-testing:node:SwingletPassProbeNode` · kind: node · class: `SwingletPassProbeNode`
- Ports: `s` (`haywire-core:type:FLOAT`)
