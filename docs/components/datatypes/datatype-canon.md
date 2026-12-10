---
serve: product
status: current
doc_template: canonical-example
scope: Read when a library needs a datatype of its own — IType subclasses (PrimitiveType / BaseType) registered with @type
see-also:
  - ../adapters/adapter-canon.md
  - ../../guides/ports.md
  - ../../reference/glossary.md
  - ../../reference/component-naming.md
---

# Datatype — Canonical Example

A **datatype** says what kind of value a port carries: its pin colour, the wire it
travels on, its default, how it is saved. It holds no value itself; the port's field
stores the value, and a worker reads it bare (a `float`, your dataclass instance). You
write one when your library's values have a meaning or a shape no existing type has: a
temperature, a point, a mesh. You don't write one for another default or another widget:
those belong to the port ([`as_inlet`](../../reference/api/IType.md#as_inlet)).

## The contract

| You write | What it is | Contract |
|---|---|---|
| the decorator | registers the type with its default, wire and appearance | [`@type`](../../reference/api/type.md) |
| a derived type | a subclass of a registered type such as [`FLOAT`](../../reference/api/types.md#float) | [`@type`](../../reference/api/type.md) |
| a new primitive | one Python value, stored bare | [`PrimitiveType`](../../reference/api/PrimitiveType.md) |
| its field | the coercion every write passes through | [`PrimitiveField`](../../reference/api/PrimitiveField.md) |
| a structured type | a dataclass whose instance is the value | [`BaseType`](../../reference/api/BaseType.md) |
| `to_dict()` / `from_dict()` | how a port saves and loads the value | [`PrimitiveType.from_dict`](../../reference/api/PrimitiveType.md#from_dict), [`BaseType.from_dict`](../../reference/api/BaseType.md#from_dict) |

A node declares ports of the type with `as_inlet`, `as_outlet` and `as_config`
([ports](../../guides/ports.md)). Two more families exist, and libraries rarely add to
either: [`CompoundType`](../../reference/api/CompoundType.md), N elements of one type
(`ARRAY[FLOAT]`), and the wrapper [`OPTIONAL[T]`](../../reference/api/types.md#optional),
a value or its absence ([ADR 0033](../../adr/0033-absence-is-a-type.md)).

## Examples

### A derived type

```python
--8<-- "barn/haybale-testing/haybale_testing/types/test_types.py:test_temperature_type"
```

from: `TEST_TEMPERATURE` — registry_key: `haybale-testing:type:TEST_TEMPERATURE`

It inherits `TEST_FLOAT`'s field, saving and adapters, and replaces the label, colour
and default. `hidden=True` keeps the testing library's types out of the studio's pickers.

### A new primitive

```python
--8<-- "barn/haybale-testing/haybale_testing/types/test_types.py:test_int_type"
```

from: `TEST_INT` — registry_key: `haybale-testing:type:TEST_INT`

### A structured type

```python
--8<-- "barn/haybale-testing/haybale_testing/types/test_types.py:test_point_type"
```

from: `TEST_POINT` — registry_key: `haybale-testing:type:TEST_POINT`

`tests/barn/test_datatype_examples.py` checks each one's default, coercion, and save and
load; `tests/core/test_graph/test_edges.py` checks that a `TEST_TEMPERATURE` outlet
feeds a `TEST_FLOAT` inlet and that a `TEST_FLOAT` outlet does not reach a
`TEST_TEMPERATURE` inlet.

## Rules

- **A primitive saves its value as it is.** The inherited `to_dict` and `from_dict`
  work while the value is JSON (a number, a string, a bool); a value that is not, such
  as a vector or a path, needs both overridden. A value missing from what was saved
  loads as the `@type` default. A derived type inherits its parent's.
- **A list or dict in `default=` is shared.** Every field of the type is built from the
  one `default` dict, so until [#386](https://github.com/going-haywire/haywire/issues/386)
  is fixed a list in it is the same list in every port and in the type itself: one
  node's change reaches them all. Copy it in the dataclass's `__post_init__`
  (`self.items = list(self.items)`).
- **A primitive never holds `None`.** `@type` refuses a primitive whose default is
  `None`. A value that may be absent is [`OPTIONAL[T]`](../../reference/api/types.md#optional).
- **A structured type saves its fields as they are.** That works while every field is
  JSON; a numpy array or a file handle needs `to_dict` and `from_dict` both overridden.
- **A derived type connects up, not down.** A `TEMPERATURE` outlet feeds a `FLOAT`
  inlet as it is; a `FLOAT` outlet reaches a `TEMPERATURE` inlet only through an
  [adapter](../adapters/adapter-canon.md). Derive only where every value of your type
  is a valid value of the parent.
- **A type needs a wire type.** Pass `wire_type=`[`DataWire`](../../reference/api/DataWire.md)
  for an ordinary value, or derive from a type that has one; `@type` refuses a type
  without one, whose pins could never link ([ADR 0105](../../adr/0105-how-an-edge-carries-a-value-to-a-port.md)).
- **The widget belongs to the port.** `widget_key` on `@type` gives every port of the
  type that widget. Name it on the port instead (`as_inlet(id, widget=...)`), unless no
  other control makes sense for the type, as with a fixed list of options.
- **The class name is the registry id.** Name the class by
  [component naming](../../reference/component-naming.md): `SCREAMING_SNAKE`, head noun
  last (`RGB_IMAGE`).

Converting between your type and others: [adapters](../adapters/adapter-canon.md).
