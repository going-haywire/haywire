# Promote setting

Promote a settings field to a data port. One undo step.

## Agent Instructions

Promote a settings field to a live data port, so it can be wired instead of just set directly. accessor is the settings-bag accessor (e.g. 'depth') and field the field name within it — both come from a haybale-graph-editor_inspect_node settings row. direction is one of inlet/outlet/config (default inlet); an invalid direction raises bad_direction, and a field that can't be promoted raises not_promotable. One undo step on the shared undo timeline.

## Reference

- Key: `haybale-graph-editor:farmhand:promote_setting` · kind: farmhand · class: `GraphEditorPromoteSettingTool`
- input_schema: `{'type': 'object', 'properties': {'binding_id': {'type': 'string'}, 'node_id': {'type': 'string'}, 'accessor': {'type': 'string'}, 'field': {'type': 'string'}, 'direction': {'type': 'string', 'default': 'inlet'}}, 'required': ['binding_id', 'node_id', 'accessor', 'field']}`
- annotations: `{'read_only_hint': False, 'destructive_hint': False, 'idempotent_hint': False, 'open_world_hint': False}`
