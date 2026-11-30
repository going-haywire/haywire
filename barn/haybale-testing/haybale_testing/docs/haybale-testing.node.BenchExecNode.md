# Bench Exec

FROZEN: minimal EXEC in→out conduit for measuring control-edge payload forwarding.

Single EXEC inlet/outlet pass-through. Worker only advances.

## Inlets

- **Execution Signal** · `EXEC` — Signal for controlling execution flow between nodes

## Outlets

- **Execution Signal** · `EXEC` — Signal for controlling execution flow between nodes

## Reference

- Key: `haybale-testing:node:BenchExecNode` · kind: node · class: `BenchExecNode`
- Ports: `exec_in` (`haywire-core:type:EXEC`), `exec_out` (`haywire-core:type:EXEC`)
