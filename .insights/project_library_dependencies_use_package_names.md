---
name: linked_libraries are module names, not library ids
description: `linked_libraries` in haybale.toml takes Python module names (haybale_studio), not distribution names; a hyphen is rejected at read time, but a misspelled module name passes and silently matches nothing
type: project
---

The rule: [`linked_libraries`](../docs/reference/files/haybale-toml.md#linked_libraries) in
the haybale.toml reference, and the haybale canon's hot-reload section.

The trap left over: the read-time check (`_validate_linked_libraries`) only checks that each
entry looks like a module name, so a distribution name (`haybale-studio`) is refused, but a
misspelled or wrong module name (`graph_editor` for `haybale_graph_editor`) passes. Its
scope (`"graph_editor."`) matches no module, and hot reload from that dependency silently
never reaches the library: no test fails, no error at startup; you notice only when an edit
in the dependency does not re-register your components. Valid names are the package folders:
`find barn -maxdepth 3 -name "__init__.py" -path "*/haybale_*/__init__.py"`.
