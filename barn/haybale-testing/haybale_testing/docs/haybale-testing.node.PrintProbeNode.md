# Print Probe

Test version of Logger — logs a message and continues flow

Test-only control node that logs a message.

Mirrors the port shape of ``haybale_core``'s ``LoggerNode``
(``exec`` inlet, ``done`` outlet, ``prepend`` + ``message`` STRING inlets)
so framework execution tests can use a testbed-owned sink instead of
reaching into another library.

## Inlets

- **Execution Signal** · `EXEC` — Signal for controlling execution flow between nodes
- **Prepend** · `STRING` — Text data
- **String** · `STRING` — Text data

## Outlets

- **Execution Signal** · `EXEC` — Signal for controlling execution flow between nodes

## Reference

- Key: `haybale-testing:node:PrintProbeNode` · kind: node · class: `PrintProbeNode`
- Ports: `exec` (`haywire-core:type:EXEC`), `done` (`haywire-core:type:EXEC`), `prepend` (`haywire-core:type:STRING`), `message` (`haywire-core:type:STRING`)
