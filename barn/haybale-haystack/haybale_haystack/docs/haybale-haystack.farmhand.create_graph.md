# Create graph

Create a new untitled graph (appears in open browser sessions).

## Agent Instructions

Create a new untitled, unsaved graph and return its binding_id. The graph appears in any open studio browser session immediately. It has no nodes yet — follow with haybale-graph-editor_add_node, then haybale-haystack_save_graph (it stays unsaved until you do).

## Reference

- Key: `haybale-haystack:farmhand:create_graph` · kind: farmhand · class: `HaystackCreateGraphTool`
- input_schema: `{'type': 'object', 'properties': {}, 'required': []}`
- annotations: `{'read_only_hint': False, 'destructive_hint': False, 'idempotent_hint': False, 'open_world_hint': False}`
