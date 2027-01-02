# Control Switch

Switches control flow based on condition

Triggered when execution is switching control flow based on condition.

## Inlets

- **Execute** · `EXEC` — Compares Compare with With and fires True or False
- **Compare** · `INT` — The value tested
- **With** · `INT` — The value Compare is tested against

## Config

- **Data Type** · `STRING` — Type of the two values compared; changing it rebuilds Compare and With
- **Condition** · `STRING` — How Compare is tested against With

## Outlets

- **True** · `EXEC` — Fires when the comparison holds
- **False** · `EXEC` — Fires when the comparison fails
- **Test** · `INT` — Not written by the node; it always holds 0

## Reference

- Ports: `exec` (`haywire-core:type:EXEC`), `DataType` (`haywire-core:type:STRING`), `true` (`haywire-core:type:EXEC`), `false` (`haywire-core:type:EXEC`), `test` (`haywire-core:type:INT`), `condition` (`haywire-core:type:STRING`), `compare` (`haywire-core:type:INT`), `with` (`haywire-core:type:INT`)
