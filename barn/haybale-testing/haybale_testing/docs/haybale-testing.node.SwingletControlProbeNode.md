# Swinglet Control Probe

Test-only: a control node with an exec swinglet that counts its runs.

Control node with an `EXEC` swinglet `flow`. Each run increments `runs` and returns `flow`.

## Swinglets

- **Execution Signal** · `EXEC` — Signal for controlling execution flow between nodes

## Reference

- Key: `haybale-testing:node:SwingletControlProbeNode` · kind: node · class: `SwingletControlProbeNode`
- Ports: `flow` (`haywire-core:type:EXEC`)
