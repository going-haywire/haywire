# Logger

Log a message to the Python logging system at a configurable severity

Logs a message through Python's logging system at a configurable severity.

can be configured to log at DEBUG, INFO, WARNING, ERROR, or CRITICAL levels
by setting the `severity` config property. The message is prepended with a user-defined string.

## Inlets

- **Execution Signal** · `EXEC` — Logs Prepend followed by Message at the chosen severity
- **Prepend** · `STRING` — Text put before Message, with no space between
- **String** · `STRING` — The text to log

## Config

- **Severity** · `STRING` — Log level the message is logged at

## Outlets

- **Execution Signal** · `EXEC` — Fires once the message is logged

## Reference

- Ports: `exec` (`haywire-core:type:EXEC`), `done` (`haywire-core:type:EXEC`), `severity` (`haywire-core:type:STRING`), `prepend` (`haywire-core:type:STRING`), `message` (`haywire-core:type:STRING`)
