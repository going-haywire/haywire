# Swinglet Echo Probe

Test-only: a data node whose float swinglet records an arrival and writes it plus one.

Data node with a float swinglet `s`.

`on_change` records each arriving value in `changes`,
then writes that value plus one to `s`.

## Swinglets

- **Float** · `FLOAT` — Decimal number

## Reference

- Key: `haybale-testing:node:SwingletEchoProbeNode` · kind: node · class: `SwingletEchoProbeNode`
- Ports: `s` (`haywire-core:type:FLOAT`)
