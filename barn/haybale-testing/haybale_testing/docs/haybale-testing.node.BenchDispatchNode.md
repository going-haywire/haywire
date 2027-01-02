# Bench Dispatch

FROZEN: control node with no data ports, for measuring _execute dispatch overhead.

EXEC inlet `exec_in` and outlet `exec_out`; the worker does nothing and returns None.

## Inlets

- **Execution Signal** · `EXEC` — Signal for controlling execution flow between nodes

## Outlets

- **Execution Signal** · `EXEC` — Signal for controlling execution flow between nodes

## Reference

- Ports: `exec_in` (`haywire-core:type:EXEC`), `exec_out` (`haywire-core:type:EXEC`)
