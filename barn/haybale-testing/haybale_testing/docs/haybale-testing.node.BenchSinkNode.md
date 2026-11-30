# Bench Sink

FROZEN: control node with one data inlet, ending the branch.

EXEC inlet `exec_in` and FLOAT data inlet `x`; the worker ends the branch.

## Inlets

- **Execution Signal** · `EXEC` — Signal for controlling execution flow between nodes
- **Float** · `FLOAT` — Decimal number

## Reference

- Key: `haybale-testing:node:BenchSinkNode` · kind: node · class: `BenchSinkNode`
- Ports: `exec_in` (`haywire-core:type:EXEC`), `x` (`haywire-core:type:FLOAT`)
