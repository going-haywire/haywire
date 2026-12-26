# On Change Probe

Test-only: a file path inlet and config that record what their change handler receives.

Data node with a `File Path` inlet `path_in`, config `path_config` and outlet `path_out`.

Each change to either port appends the port's id and the value its handler
received to `heard`.

## Inlets

- **File Path** · `FILE_PATH` — A file inside a named volume such as the project folder or `models`.

## Config

- **File Path** · `FILE_PATH` — A file inside a named volume such as the project folder or `models`.

## Outlets

- **File Path** · `FILE_PATH` — A file inside a named volume such as the project folder or `models`.

## Reference

- Ports: `path_in` (`haywire-core:type:FILE_PATH`), `path_config` (`haywire-core:type:FILE_PATH`), `path_out` (`haywire-core:type:FILE_PATH`)
