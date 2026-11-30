# Pooled

Multi-source aggregation

Pooled compound type for multi-source aggregation.

Pooled inlets accept connections from multiple upstream nodes
and aggregate their values into a dictionary keyed by source ID.

Usage:
    # Pooled floats
    POOLED[FLOAT].as_inlet(id='values')

    # Pooled meshes
    POOLED[MeshData].as_inlet(id='mesh_collection')

Note: Pooled is INLET-ONLY - cannot be used with outlets!

Its field keeps one value per source, so the inlet takes many edges (see `DataPort.takes_many_links`).

Important:
    as_inlet() refuses a wire_type kwarg; the port travels on its element type's wire type.

Storage: PooledField stores Dict[str, T] with unwrapped values
Worker Access: Dict[str, T] or List[T]

Hooks:
- _validate_port_type: Overridden to prevent outlets
- _configure_port: takes the element's colour and refuses a control element

## Reference

- Key: `haybale-core:type:POOLED` · kind: type · class: `POOLED`
- default: `{'value': {}}`
- color: `#9c27b0`
