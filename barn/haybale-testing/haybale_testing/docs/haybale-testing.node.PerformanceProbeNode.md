# Performance Probe

Helps test performance of execution system

Triggered when execution is switching control flow based on condition.

## Inlets

- **Execute** · `EXEC` — Signal for controlling execution flow between nodes

## Config

- **Port Count** · `INT` — Whole number

## Outlets

- **Trigger** · `EXEC` — Signal for controlling execution flow between nodes

## Reference

- Key: `haybale-testing:node:PerformanceProbeNode` · kind: node · class: `PerformanceProbeNode`
- Ports: `exec` (`haywire-core:type:EXEC`), `port_count` (`haywire-core:type:INT`), `trigger` (`haywire-core:type:EXEC`)
