# Array Exec Probe

Test-only: an array-of-EXEC outlet and inlet on a control node.

Control node with an `ARRAY[EXEC]` outlet and inlet.

Set `emit` to a list and the worker writes it to `exec_list_out` and fires
that outlet. The worker stores what arrived on `exec_list_in` in `received`.

## Inlets

- **Execution Signal** · `EXEC` — Signal for controlling execution flow between nodes
- **Array** · `ARRAY` — Homogeneous typed array

## Outlets

- **Array** · `ARRAY` — Homogeneous typed array

## Reference

- Key: `haybale-testing:node:ArrayExecProbeNode` · kind: node · class: `ArrayExecProbeNode`
- Ports: `exec_in` (`haywire-core:type:EXEC`), `exec_list_in` (`haybale-core:type:ARRAY`), `exec_list_out` (`haybale-core:type:ARRAY`)
