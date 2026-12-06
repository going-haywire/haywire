---
serve: product
status: current
doc_template: canonical-example
scope: Read when two datatypes should connect by conversion — @adapter and BaseAdapter, convert / get_test_value, how the studio chains and tests adapters
see-also:
  - ../datatypes/datatype-canon.md
  - ../../architecture/execution/edges/edges-arch.md
  - ../../reference/glossary.md
---

# Adapter — Canonical Example

An **adapter** converts a value of one datatype into another, so that the user can
connect an outlet to an inlet of a different type. You write one when your library's
type should connect to existing ones (a `Temperature` to [`FLOAT`](../../reference/api/types.md#float)), or when
two existing types lack a conversion. You don't write one for a type derived from
another: a derived type connects to its ancestors as it is.

## The contract

| You write | What it is | Contract |
|---|---|---|
| the decorator | the pair of types the adapter converts between | [`@adapter`](../../reference/api/adapter.md) |
| the class | one conversion step | [`BaseAdapter`](../../reference/api/BaseAdapter.md) |
| `convert()` | the conversion, on unwrapped values | [`BaseAdapter.convert`](../../reference/api/BaseAdapter.md#convert) |
| `get_test_value()` | a sample input, run through the chain before an edge links | [`BaseAdapter.get_test_value`](../../reference/api/BaseAdapter.md#get_test_value) |

You write single steps; the studio assembles them into a chain per edge, up to three
adapters long, and tests the chain when the edge is built. How it picks the chain is in
[`BaseAdapter`](../../reference/api/BaseAdapter.md); when it builds and rebuilds one, in
[edges](../../architecture/execution/edges/edges-arch.md).

## Example

```python
--8<-- "barn/haybale-testing/haybale_testing/adapters/test_adapters.py:bool_to_int_adapter"
```

from: `BoolToIntAdapter` — registry_key: `haybale-testing:adapter:BoolToIntAdapter`

The same file registers `TEST_INT → TEST_FLOAT` and `TEST_FLOAT → TEST_STRING`, so a
`TEST_BOOL` outlet connects to a `TEST_STRING` inlet through all three, with no adapter
written for that pair. `tests/core/test_graph/test_edges.py` checks each chain, one to
three adapters long.

## Rules

- **Return the bare value.** `convert()` receives and returns unwrapped values (a
  `float`, your dataclass instance), never a datatype such as `FLOAT(value)`; the field
  of the target type wraps it.
- **A test value the conversion accepts.** The chain runs on it each time an edge is
  built; an exception refuses the edge, so a test value outside the valid range makes
  the pair unconnectable.
- **An adapter serves every type derived from its source.** One from `FLOAT` also
  converts a `TEMPERATURE` derived from it, so a narrowing adapter (`FLOAT → INT`)
  applies to every float-like type in every installed library. Write it only where that
  is right for all of them.
- **The reverse direction is its own adapter.** A parent type does not connect to a
  type derived from it (not every float is a valid temperature) until an adapter
  registers that pair.
- **Two adapters for one pair:** the higher `priority` wins.
- **Chains stop at three.** A conversion that needs four steps finds no path; register
  a direct adapter for it.

Declaring the types an adapter converts between: [datatypes](../datatypes/datatype-canon.md).
