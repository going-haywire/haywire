# Bench Control Sink

FROZEN: control node with one data inlet, ending the branch.

EXEC inlet `exec_in`, FLOAT data inlet `x` and EXEC outlet `exec_out`; the worker ends the branch.

## Inlets

- **Execution Signal** · `EXEC` — Signal for controlling execution flow between nodes
- **Float** · `FLOAT` — Decimal number

## Outlets

- **Execution Signal** · `EXEC` — Signal for controlling execution flow between nodes

## Reference

- Ports: `exec_in` (`haywire-core:type:EXEC`), `x` (`haywire-core:type:FLOAT`), `exec_out` (`haywire-core:type:EXEC`)
