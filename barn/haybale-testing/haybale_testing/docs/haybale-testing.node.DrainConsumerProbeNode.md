# Drain Consumer Probe

Test-only control node taking everything queued on its drain inlet, once per run

Test-only consumer: each run takes the `queue` drain inlet.

The test reads `taken`, every value taken in order, `batches`, how many values each
run took, `dropped`, the total the inlet discarded to its limit, and `threads`, the
names of the threads it ran on.

## Inlets

- **Execution Signal** · `EXEC` — Signal for controlling execution flow between nodes
- **Drain** · `DRAIN` — Every value its edge delivers, queued until the node takes them

## Outlets

- **Execution Signal** · `EXEC` — Signal for controlling execution flow between nodes

## Reference

- Key: `haybale-testing:node:DrainConsumerProbeNode` · kind: node · class: `DrainConsumerProbeNode`
- Ports: `exec_in` (`haywire-core:type:EXEC`), `queue` (`haybale-core:type:DRAIN`), `exec_out` (`haywire-core:type:EXEC`)
