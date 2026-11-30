# Drain Producer Probe

Test-only control node writing 0, 1, 2, ... to its outlet, one value per run

Test-only producer: each run writes the next count to `value`, starting at 0.

The test reads `written`, the number of values written so far, and `threads`, the
names of the threads it ran on.

## Inlets

- **Execution Signal** · `EXEC` — Signal for controlling execution flow between nodes

## Outlets

- **Float** · `FLOAT` — Decimal number
- **Execution Signal** · `EXEC` — Signal for controlling execution flow between nodes

## Reference

- Key: `haybale-testing:node:DrainProducerProbeNode` · kind: node · class: `DrainProducerProbeNode`
- Ports: `exec_in` (`haywire-core:type:EXEC`), `value` (`haywire-core:type:FLOAT`), `exec_out` (`haywire-core:type:EXEC`)
