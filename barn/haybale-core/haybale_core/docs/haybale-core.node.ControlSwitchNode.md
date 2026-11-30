# Control Switch

Switches control flow based on condition

Triggered when execution is switching control flow based on condition.

## Inlets

- **Execute** · `EXEC` — Signal for controlling execution flow between nodes
- **Compare** · `INT` — Whole number
- **With** · `INT` — Whole number

## Config

- **Data Type** · `STRING`
- **Condition** · `STRING` — set form of comparison

## Outlets

- **True** · `EXEC` — Signal for controlling execution flow between nodes
- **False** · `EXEC` — Signal for controlling execution flow between nodes
- **Test** · `INT` — Whole number

## Reference

- Key: `haybale-core:node:ControlSwitchNode` · kind: node · class: `ControlSwitchNode`
- Ports: `exec` (`haywire-core:type:EXEC`), `DataType` (`haywire-core:type:STRING`), `true` (`haywire-core:type:EXEC`), `false` (`haywire-core:type:EXEC`), `test` (`haywire-core:type:INT`), `condition` (`haywire-core:type:STRING`), `compare` (`haywire-core:type:INT`), `with` (`haywire-core:type:INT`)
