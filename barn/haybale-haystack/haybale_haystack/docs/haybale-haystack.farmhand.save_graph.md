# Save graph

Save an open graph; save_as writes to a new path.

## Agent Instructions

Save an open graph (by binding_id) to its current path. Pass save_as=<path> (relative to the workspace root) to write to a new path instead — e.g. to save an untitled graph from haybale-haystack_create_graph for the first time. Raises graph_not_found for an unknown binding_id, access_denied when the write is a macro document (.hwm) and the token is below admin, save_failed if the write itself fails. A graph saved into one of the project's libraries' example folders is checked like haywire docs does; what would not work where the library is installed comes back as example_problems.

## Reference

- input_schema: `{'type': 'object', 'properties': {'binding_id': {'type': 'string'}, 'save_as': {'type': 'string', 'default': None}}, 'required': ['binding_id']}`
- annotations: `{'read_only_hint': False, 'destructive_hint': False, 'idempotent_hint': False, 'open_world_hint': False}`
