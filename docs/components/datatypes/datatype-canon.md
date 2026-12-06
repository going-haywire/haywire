---
serve: product
status: draft
doc_template: canonical-example
scope: Authoring IType subclasses (PrimitiveType / BaseType) and registering them with the type registry via @type
see-also:
  - ../../architecture/execution/edges/edges-arch.md
  - ../adapters/adapter-canon.md
  - ../../reference/glossary.md
  - ../../reference/component-naming.md
---

# Datatype — Canonical Example

## 1. What it solves

A **datatype** in haywire is the *descriptor* of what kind of value flows through a port. It does **not** store data itself — that is the job of the matching [`DataField`](../../reference/api/DataField.md), selected by the framework based on the type category. As a node author, you define a type when you need to:

- Carry a value with a specific Python representation (`float`, `int`, `str`, `bool`, `bytes`)
- Carry a structured object with multiple attributes (a `Frame`, a `Color`, a `MeshData`)
- Carry a control or callback signal ([`EXEC`](../../reference/api/types.md#exec), [`CALLBACK`](../../reference/api/types.md#callback))

Once registered with [`@type`](../../reference/api/type.md), your datatype becomes available to every node in your library: `MyType.as_inlet('id')` and `MyType.as_outlet('id')` work in any `init()` method, the canvas renders ports in the type's colour, and the adapter system can route values to/from compatible types.

## 2. How it fits

```text
Type definition          Field selection            Worker sees
────────────────         ────────────────           ────────────
PrimitiveType[T]    →    PrimitiveField        →    T (unwrapped)
BaseType            →    BaseField             →    instance of your class
ARRAY[T]        →    ArrayField            →    list[T]
POOLED[T]       →    PooledField           →    dict[node_id, T]
```

You define the type. The framework instantiates the right field. The worker function sees the unwrapped value (for primitives) or the instance itself (for [`BaseType`](../../reference/api/BaseType.md)).

**Boundaries.** Three categories cover everything:

- **[`PrimitiveType[T]`](../../reference/api/PrimitiveType.md)** — wraps a single Python built-in.
- **[`BaseType`](../../reference/api/BaseType.md)** — a structured object, declared as `@dataclass`.
- **[`CompoundType[T]`](../../reference/api/CompoundType.md)** — a typed collection. The core library already provides `ARRAY` and `POOLED`; you almost never define new compound types.

Adapters live in [components/adapters](../adapters/adapter-canon.md); how the chain is built and tested at edge-link time lives in [architecture/execution/edges](../../architecture/execution/edges/edges-arch.md).

## 3. Important concepts

**The [`@type`](../../reference/api/type.md) decorator.** Single decorator for every datatype, primitive or complex. It validates the `default` dict, attaches `class_identity` (a `DataTypeIdentity`), and derives `class_library` from the module path. `default` is the only required parameter.

**`default` dict.** Constructor kwargs for the default instance. For primitives: `{'value': <val>}` (or just the bare value, which the decorator auto-wraps). For `@dataclass` complex types: `{'attr1': v1, 'attr2': v2}` — keys must match the dataclass fields.

**`wire_type`.** The wire type values of this type travel on: a class such as [`DataWire`](../../reference/api/DataWire.md), [`ControlWire`](../../reference/api/ControlWire.md) or [`CallbackWire`](../../reference/api/CallbackWire.md) (imported from `haywire.barn.builtin.wires`), or one your library defines (see [ADR 0042](../../adr/0042-wire-types-replace-flowtype.md)). Ordinary value-carrying datatypes name [`DataWire`](../../reference/api/DataWire.md). A derived type inherits its parent's; a container or wrapper that names none (`ARRAY[T]`, `POOLED[T]`) takes its element's. [`@type`](../../reference/api/type.md) refuses a type that has none and is not a container, a wrapper or [`ADD`](../../reference/api/types.md#add): its pins could never link. Whether a type has a widget is the author's call; a widget writes only to a field that can hold an own value. A wire type that declares `holds_absence` ([`CallbackWire`](../../reference/api/CallbackWire.md)) lets its types hold `None`: declare `default=None` and the type's fields start absent, primitive and dataclass alike, and a pool of the type drops an absent entry. Absence is "no subscription" for a callback type; every present value, an empty name included, is a real one. Containers and wrappers of such a type keep their own fields. A port derives its wire type from its type; it is never passed per port or saved.

**Inheritance.** A derived type inherits its parent's full identity (`color`, `widget_key`, `wire_type`, …) and overrides only the parameters you pass to its [`@type`](../../reference/api/type.md). Derived types are **automatically compatible with ancestors** for connections — child→parent works as a passthrough; child→sibling-of-parent walks up to the parent's adapter; parent→child still requires an explicit adapter.

**Serialization.** Override `to_dict()` / `from_dict()` when your type has non-serializable attributes (numpy arrays, file handles). For simple `@dataclass` types, `dataclasses.asdict(self)` and `cls(**data)` work automatically — no override needed. A field that can hold absence saves an absent value as JSON `null` itself, so a type's `from_dict` never receives `None`. A custom [`DataField`](../../reference/api/DataField.md) implements `_own_to_dict()` / `_own_from_dict()` for a present value; the base `to_dict()` / `from_dict()` handle absence. A container field saves each item the way a field of its element type does ([`element_to_dict`](../../reference/api/element_to_dict.md)).

**Custom field for type coercion.** If incoming values may need casting (e.g. an int arriving where you want a guaranteed float), define a [`PrimitiveField`](../../reference/api/PrimitiveField.md) subclass that overrides `_set_own()` — the hook that checks, coerces and stores a field's own value, which the framework also runs for an edge's value — and assign it as `MyType.field_class = MyTypeField` *after* both classes exist. The built-in [`FLOAT`](../../reference/api/types.md#float)/[`INT`](../../reference/api/types.md#int)/[`BOOL`](../../reference/api/types.md#bool) types use this pattern.

**Widget binding.** Set `widget_key=` and `widget_config=` on the type when **every port** of this type should use the same widget. **Discouraged for general use** — the codebase's [`@type`](../../reference/api/type.md) docstring marks `widget_key`/`widget_config` as `NOT RECOMMENDED`. Prefer per-port widget overrides via `as_inlet(widget_key=...)` unless you have a specific reason (e.g. the fixed options of `MATH_OPERATION`, where a [`MenuWidget`](../../reference/api/MenuWidget.md) is the only sensible UI).

**`store_strategy`.** Enum ([`StoreStrategy`](../../reference/api/StoreStrategy.md)) on `DataTypeIdentity` controlling when field values persist on save. Default is `NONE`. Older docs may refer to a `store_data: bool` parameter — that name is out of date; the current code uses `store_strategy: StoreStrategy`.

**[`@adapter`](../../reference/api/adapter.md)-paired types.** If two types should interop, write an adapter in [components/adapters](../adapters/adapter-canon.md). The adapter system chains automatically: `INT → FLOAT` and `FLOAT → STRING` together yield `INT → STRING` for free, no explicit chain adapter needed.

### The four families

Every IType belongs to exactly one, and the choice is not cosmetic — other subsystems dispatch on it.

| Family | Holds | Storage | Parameterised |
|---|---|---|---|
| [`PrimitiveType`](../../reference/api/PrimitiveType.md) | one unwrapped primitive | [`PrimitiveField`](../../reference/api/PrimitiveField.md) | no |
| [`BaseType`](../../reference/api/BaseType.md) | a structured instance (the instance IS the data) | `BaseField` | no |
| [`CompoundType`](../../reference/api/CompoundType.md) | **N** elements of one IType | `CompoundField` subclasses | `ARRAY[FLOAT]` |
| `WrapperType` | **exactly one** value of another IType, **or absence** | the element's field class, made absence-tolerant | [`OPTIONAL[INT]`](../../reference/api/types.md#optional) |

Two rules worth knowing before you add a type:

**A [`PrimitiveType`](../../reference/api/PrimitiveType.md) cannot hold absence.** `PrimitiveType.__init__` treats `None` as "not supplied" at every step and raises if one survives the fallbacks, so [`@type(default={'value': None})`](../../reference/api/type.md) on a primitive is a latent `TypeError` — `create_field()` never instantiates the type, but `create_default()` and `PrimitiveField.to_dict()` do. A type whose domain includes absence belongs in `WrapperType`, or on a wire type that `holds_absence`, whose fields store `None` without instantiating the type (ADR 0046).

**[`CompoundType`](../../reference/api/CompoundType.md) means "container", and code acts on that.** `AdapterFactory` builds element-wise adapter chains for compounds, and `pin_render` gives them collection iconography. A type holding zero-or-one that inherited [`CompoundType`](../../reference/api/CompoundType.md) for the parameterisation machinery would get both behaviours silently and wrongly. That is why `WrapperType` exists as a separate family rather than as a [`CompoundType`](../../reference/api/CompoundType.md) subclass — see [ADR 0033](../../adr/0033-absence-is-a-type.md).

**Parameterised identity differs between the two.** A [`CompoundType[T]`](../../reference/api/CompoundType.md) **shares** its parent's `class_identity`, so every `ARRAY[*]` reports one colour and one widget key and differs only in its element. A `WrapperType[T]` stamps a **per-parameterisation** identity instead: it keeps the wrapper's `registry_key` and `widget_key` (a graph must resolve back to the wrapper, and the wrapper's own widget renders the row) but takes the element's colour and declared widget properties — without which [`OPTIONAL[VEC3F]`](../../reference/api/types.md#optional) would reach [`VectorWidget`](../../reference/api/VectorWidget.md) with no `vec_meta` and be unrenderable.

## 4. Live examples from the codebase

Source: `barn/haybale-example/haybale_example/types/`

**Derived primitive type** — `TEMPERATURE` extends [`FLOAT`](../../reference/api/types.md#float) with a custom widget binding. Inherits all FLOAT adapters automatically; a `TEMPERATURE` outlet connects to any [`FLOAT`](../../reference/api/types.md#float) inlet with no extra adapter:

```python
--8<-- "barn/haybale-example/haybale_example/types/specs.py:temperature_type"
```

from: `TEMPERATURE` — registry_key: `haybale-example:type:TEMPERATURE`

**Derived type with widget and enum choices** — `MATH_OPERATION` extends [`STRING`](../../reference/api/types.md#string) and pins a [`MenuWidget`](../../reference/api/MenuWidget.md) with a fixed option list at the type level:

```python
--8<-- "barn/haybale-example/haybale_example/types/math.py:math_operation_type"
```

from: `MATH_OPERATION` — registry_key: `haybale-example:type:MATH_OPERATION`

**Compound type** — `STRING_MAP` is a [`CompoundType[T]`](../../reference/api/CompoundType.md) for string-keyed maps. Demonstrates the compound category: parameterisable (`STRING_MAP[FLOAT]`), custom `field_class` assigned post-definition, no `value` property (compound types are descriptors, not instances):

```python
--8<-- "barn/haybale-example/haybale_example/types/string_map.py:string_map_type"
```

from: `STRING_MAP` — registry_key: `haybale-example:type:STRING_MAP`

**Wrapper type** — [`OPTIONAL`](../../reference/api/types.md#optional) is the framework's only `WrapperType`. The whole type is a decorator plus a docstring: `__class_getitem__` on the family base derives the absence-tolerant `field_class`, stamps the merged identity, and refuses to wrap another wrapper:

```python
--8<-- "packages/haywire-core/src/haywire/barn/builtin/types/optional.py:optional_type"
```

from: `OPTIONAL` — registry_key: `haywire-core:type:OPTIONAL`

What these examples exercise:

| Concept | Where it shows up |
|---|---|
| [`@type`](../../reference/api/type.md) on a derived [`PrimitiveType`](../../reference/api/PrimitiveType.md) (FLOAT subclass) | `TEMPERATURE` |
| Value field inherited from the parent | `TEMPERATURE` inherits FLOAT's `value` field |
| Per-type `widget_key` + `widget_config` | `TEMPERATURE`, `MATH_OPERATION` |
| [`@type`](../../reference/api/type.md) on a derived STRING with enum choices | `MATH_OPERATION` |
| `default` as bare value (auto-wrapped to `{'value': ...}`) | `MATH_OPERATION` |
| [`CompoundType[T]`](../../reference/api/CompoundType.md) for parameterisable collection types | `STRING_MAP` |
| `field_class` assigned post-definition | `STRING_MAP.field_class = MapsStringField` |
| `WrapperType[T]` for a value-or-absence type | [`OPTIONAL`](../../reference/api/types.md#optional) |
| A value that holds fields (derive from [`CARRIER`](../../reference/api/types.md#carrier), set `element_type_cls`, override `empty_value`, pass `hidden=False`) | [`BUNDLE`](../../reference/api/types.md#bundle) |
| A field class holding its own copy of a mutable default | [`MAT3`](../../reference/api/types.md#mat3) |
| `default={'value': None}` (legal only outside [`PrimitiveType`](../../reference/api/PrimitiveType.md)) | [`OPTIONAL`](../../reference/api/types.md#optional) |
| `wire_type=DataWire` explicit | `STRING_MAP` |

For everything ports-related (`as_config`, `on_change`, `on_connect`, port reconfiguration), see [guides/ports](../../guides/ports.md). For the worker function and node lifecycle, see [components/nodes](../nodes/node-canon.md).

---

## `@type` parameter reference

| Parameter | Type | Required | Default | Notes |
|---|---|---|---|---|
| `default` | `dict` | yes | — | Constructor kwargs. Primitives: `{'value': v}` or bare `v`, where `v` is not `None` ([`@type`](../../reference/api/type.md) rejects it; use [`OPTIONAL[T]`](../../reference/api/types.md#optional) for values that can be absent). Complex: `{attr: v, ...}`. |
| `label` | `str` | no | class name | Display name in UI. |
| `description` | `str` | no | docstring | Tooltip / description. |
| `color` | `str` | no | `#757575` | Hex colour for pins on the canvas. |
| `icon` | `str` | no | `None` | Pin icon (applies to all pin variants unless overridden). |
| `icon_in` / `icon_out` | `str` | no | `None` | Inlet- / outlet-specific icon override. |
| `icon_in_multi` / `icon_out_multi` | `str` | no | `None` | Multi-connection icon overrides. |
| `wire_type` | [`type[WireType]`](../../reference/api/type.md) | no | none (inherited) | [`DataWire`](../../reference/api/DataWire.md), [`ControlWire`](../../reference/api/ControlWire.md), [`CallbackWire`](../../reference/api/CallbackWire.md), or a library-defined wire type. |
| `widget_key` | `str` | no | `None` | **NOT RECOMMENDED at type level** — prefer per-port `as_inlet(widget_key=...)`. |
| `widget_config` | `dict` | no | `{}` | **NOT RECOMMENDED at type level** — see above. |
| `store_strategy` | [`StoreStrategy`](../../reference/api/StoreStrategy.md) | no | `NONE` | When to persist field values on save. (Older docs called this `store_data: bool` — out of date.) |
| `help_url` | `str` | no | `''` | External documentation link. |
| `registry_id` | `str` | no | class name | Unique ID within the library. Name the class by [component naming](../../reference/component-naming.md): `SCREAMING_SNAKE`, head noun last (`RGB_IMAGE`). |
| `deprecation_warning` | `str` | no | `None` | Emitted when the type is used. |
