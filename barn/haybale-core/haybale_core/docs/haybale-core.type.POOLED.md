# Pooled

Multi-source aggregation

An inlet that takes many edges and keeps one value per edge.

The worker reads a pooled inlet as a dict from the id of each feeding edge to that
edge's value, unwrapped (`42.0`, not `FLOAT(42.0)`). The keys are edge ids, not
node ids: two edges from one node give two entries.

```python
POOLED[FLOAT].as_inlet("values")
POOLED[MeshData].as_inlet("mesh_collection")
```

A pooled port is inlet-only: `as_outlet` raises; fan out with `ARRAY[T].as_outlet`.
The port takes its element type's colour and wire type, and `as_inlet` refuses a
`wire_type`. A control element type is refused. When the element type holds absence,
an edge that delivers nothing drops out of the dict.

## Reference

- default: `{'value': {}}`
- color: `#9c27b0`
