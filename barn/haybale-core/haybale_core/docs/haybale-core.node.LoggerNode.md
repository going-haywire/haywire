# Logger

Log a message to the Python logging system at a configurable severity

Logs a message through Python's logging system at a configurable severity.

can be configured to log at DEBUG, INFO, WARNING, ERROR, or CRITICAL levels
by setting the `severity` config property. The message is prepended with a user-defined string.

## Inlets

- **Execution Signal** · `EXEC` — Signal for controlling execution flow between nodes
- **Prepend** · `STRING` — Text data
- **String** · `STRING` — Text data

## Config

- **Severity** · `STRING` — Log level this message is emitted at.

## Outlets

- **Execution Signal** · `EXEC` — Signal for controlling execution flow between nodes

## Reference

- Key: `haybale-core:node:LoggerNode` · kind: node · class: `LoggerNode`
- Ports: `exec` (`haywire-core:type:EXEC`), `done` (`haywire-core:type:EXEC`), `severity` (`haywire-core:type:STRING`), `prepend` (`haywire-core:type:STRING`), `message` (`haywire-core:type:STRING`)
