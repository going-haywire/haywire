# Find nodes

Find nodes in installed and available libraries by words, ports and library.

## Agent Instructions

Find nodes across installed libraries and the marketplace's available ones, with node search's query grammar: words, plus tokens in:T (an inlet of type T), out:T (an outlet), type:T (either) and lib:x (libraries whose id, id after its first '-' or label starts with x). T is a type id as written in the ports (IMAGE, ARRAY[STRING]). Example: 'in:IMAGE out:MASK face'. Each node comes with its library, whether that library is installed, its ports (null when unknown) and the example graphs of its library that place it. An available library is read from its library index at the catalog row's release (network, cached); a node there is known by its key only, so words match the key's name. Narrow with lib: to fetch fewer indexes. Results are paged (limit/offset).

## Reference

- input_schema: `{'type': 'object', 'properties': {'query': {'type': 'string'}, 'limit': {'type': 'integer', 'default': 25}, 'offset': {'type': 'integer', 'default': 0}}, 'required': ['query']}`
- annotations: `{'read_only_hint': True, 'destructive_hint': False, 'idempotent_hint': False, 'open_world_hint': True}`
