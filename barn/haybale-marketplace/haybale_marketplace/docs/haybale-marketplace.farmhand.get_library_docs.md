# Get library docs

Docs for an installed library (OVERVIEW/QUICKREF/README, or its notes page) or an available one.

## Agent Instructions

Docs for an installed library (OVERVIEW/QUICKREF/README from its folder) or an available one (network fetch of its OVERVIEW.md at the catalog row's release). Pass page=notes for the author's notes page the library's haybale.toml names with `notes` (the Library Detail's Notes tab), from its folder or, not installed, from its release. Pass component=<registry_key> to fetch one component's deep doc instead (installed: wheel; available: its release). Long documents are truncated at 12000 chars with total_chars reported; pass full=true for everything.

## Reference

- input_schema: `{'type': 'object', 'properties': {'library': {'type': 'string', 'description': 'Library id, installed or in the catalog.'}, 'page': {'type': 'string', 'enum': ['overview', 'notes'], 'default': 'overview', 'description': "overview: the library's OVERVIEW (QUICKREF/README when installed without one). notes: the author's notes page its haybale.toml names."}, 'component': {'type': 'string', 'description': "A component's registry key, for its deep doc instead of a page."}, 'full': {'type': 'boolean', 'default': False, 'description': 'Return the whole document.'}}, 'required': ['library']}`
- annotations: `{'read_only_hint': True, 'destructive_hint': False, 'idempotent_hint': False, 'open_world_hint': True}`
