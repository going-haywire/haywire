# Settings Example

Scales a value by its own settings, switched by a library setting

Scales its input by `factor`, or adds it, while the library's default switch is on.

## Inlets

- **Float** · `FLOAT` — Decimal number

## Outlets

- **Float** · `FLOAT` — Decimal number

## Settings

- **Factor** (scale) · default `2.0`
- **Mode** (scale) · default `'multiply'`
- **Enabled** (scale) · default `None` — Library-wide boolean default used by test nodes

## Reference

- Ports: `value` (`haywire-core:type:FLOAT`), `result` (`haywire-core:type:FLOAT`)
- Settings: `scale.factor`, `scale.mode`, `scale.enabled`
