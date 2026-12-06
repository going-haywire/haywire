---
serve: product
status: draft
doc_template: guide
scope: Read when declaring a node's ports — as_inlet / as_outlet / as_config, primitive vs array vs pooled, worker access, port flags
see-also:
  - ../components/nodes/node-canon.md
  - ../components/datatypes/datatype-canon.md
  - ../components/widgets/widget-canon.md
  - ../architecture/execution/edges/edges-arch.md
  - ../reference/glossary.md
---

# Ports — Authoring Guide

## 1. What it solves

A **port** is a typed, directional connection point on a node. As a node author, you create ports inside `init()` by calling type factory methods — `FLOAT.as_inlet('value')`, `MeshData.as_outlet('mesh')`, `EXEC.as_inlet('trigger')` — and pass each spec to `self.add(...)`. The framework constructs the right [`DataPort`](../reference/api/DataPort.md) and attaches it to the node.

Ports are how nodes declare what they consume and produce. Once declared, they show up as pins on the canvas, accept connections, deliver values to your `worker()` function, and propagate outputs to downstream nodes. The same surface covers four distinct roles:

- **Inlets** receive data or control into the node.
- **Outlets** emit data or control out of the node.
- **Config ports** are inlets with no pin on the canvas; they configure the node from the property panel.
- **Folds** organise other ports into a collapsible container without affecting the worker contract.

## 2. How it fits

```text
Type system              Port factory          Runtime
────────────            ─────────────          ────────
FLOAT (IType cls)   →   FLOAT.as_inlet(    →   DataPort instance
                          id='value',           on node.ports[id]
                          default=0.0,          + DataField that holds the value
                          label='Value',        + wire_type (derived), socket_type, mate_type
                          widget=...)           + edge wrappers (when connected)
                          → spec dict
                                            self.add(spec) attaches it
```

`as_inlet` / `as_outlet` / `as_config` return **port specs** (dicts). `self.add(spec)` consumes the spec, builds the [`DataPort`](../reference/api/DataPort.md), attaches its matching [`DataField`](../reference/api/DataField.md), and registers it under `self.ports[id]`. From the worker, you access values via `self.value(id)` and `self.out(id, value)`.

**Boundaries.** What types exist and how to define them lives in [components/datatypes](../components/datatypes/datatype-canon.md). What widgets are bound to ports lives in [components/widgets](../components/widgets/widget-canon.md). The node lifecycle that calls your worker lives in [components/nodes](../components/nodes/node-canon.md). The runtime mechanics of edge build / adapter chain construction live in [architecture/execution/edges](../architecture/execution/edges/edges-arch.md).

## 3. Important concepts

**Four creation methods.** Every type has the same four factories:

| Method | Returns a port that... | Has a pin on the canvas? |
|---|---|---|
| `T.as_inlet(id, **kwargs)` | Receives data or control | Yes |
| `T.as_outlet(id, **kwargs)` | Emits data or control | Yes |
| `T.as_swinglet(id, **kwargs)` | May be either end of an edge (see [Swinglets](#swinglets)) | Yes |
| `T.as_config(id, **kwargs)` | Internal parameter, only visible in the property panel | No |

`as_config` builds a port with no pin and no wire type. Use it for "knobs" that the user adjusts via the property panel rather than connecting to other nodes (a mode selector, a quality preset).

**Common kwargs (all optional, pass to any of the factories).**

| Kwarg | Type | Effect |
|---|---|---|
| `label` | `str` | Display label (defaults to type's label) |
| `default` | varies | Override the type's default value |
| `widget_key` | `str` | Override the type's widget |
| `widget_config` | `dict` | Override the widget's config |
| `on_change` | `str` | Name of a node method to call when a value arrives at the port. Not accepted by `as_outlet` (raises `ValueError`): only the node writes an outlet |
| `on_connect` | `str` | Name of a node method to call when an edge connects |
| `on_disconnect` | `str` | Name of a node method to call when an edge disconnects |
| `show_widget` | [`ShowWidgetStrategy`](../reference/api/ShowWidgetStrategy.md) | When the port's inline widget renders, relative to link state (see below) |
| `single_link` | `bool` | `True` narrows a port to one edge where its link ceiling allows many (ADR 0044) |
| `store_strategy` | [`StoreStrategy`](../reference/api/StoreStrategy.md) | When values persist on graph save (older docs called this `store_data: bool` — out of date) |

The `on_change` callback is what you wire to a `hb_*` reconfigure method when a config port should rebuild dynamic ports. See [components/nodes](../components/nodes/node-canon.md#changing-ports-at-runtime) for the rejig pattern.

**Widget visibility (`show_widget`).** A [`ShowWidgetStrategy`](../reference/api/ShowWidgetStrategy.md) controlling whether a port's inline widget is rendered on the node card, relative to whether the pin is linked:

| Value | Not linked | Linked |
|---|---|---|
| `NEVER` | hidden | hidden |
| `NOT_LINKED` | shown | hidden |
| `WHEN_LINKED` | hidden | shown |
| `ALWAYS` | shown | shown |

Defaults are per-direction and usually correct without setting anything: **inlet → `NOT_LINKED`** (a connected inlet's widget is misleading, since the upstream edge overrides it), **outlet → `NEVER`** (an outlet's value is produced by the node, not entered), **config → `ALWAYS`** (a config port has no pin, so it is never linked). Because a widget can be assigned once at the type level, these defaults let the same type render an editable widget on inlets and suppress it on outlets automatically. Override per-port when needed, e.g. `FLOAT.as_inlet('gain', widget=..., show_widget=ShowWidgetStrategy.ALWAYS)`. Widgets toggle live when you connect/disconnect a pin. The full rationale is in [ADR 0003](../adr/0003-show-widget-strategy.md).

**Three port shapes per type.** Every datatype gives you three connection shapes:

```python
# Single value
FLOAT.as_inlet('threshold', default=0.5)

# Array of typed values (one connection, multiple values)
ARRAY[FLOAT].as_inlet('numbers', default={'value': [1.0, 2.0, 3.0]})

# Pooled — accepts MULTIPLE connections; values arrive as a dict
POOLED[FLOAT].as_inlet('values')
```

**Pooled is inlet-only.** `POOLED[T].as_outlet(...)` is invalid and raises an error.

**Outlets take no `on_change`.** `on_change` reports what a node receives; the node's own `out()` never fires it, so `as_outlet(..., on_change=...)` raises `ValueError` at declaration (ADR 0048).

**Worker access — three patterns.**

```python
def worker(self, context: ExecutionContext, value: float, name: str = 'default'):
    # Pattern A — named parameter binding (preferred when ports are static)
    # Parameter name MUST match the inlet ID
    print(value, name)

    # Pattern B — explicit accessor (use when you need dynamic access)
    threshold = self.value('threshold')

    # Pattern C — port object access (for connection-state checks)
    if self.ports['optional_input'].is_linked():
        v = self.value('optional_input')

    # Writing outlets
    self.out('result', value * 2.0)
```

`self.value(id)` returns the unwrapped value. `self.out(id, value)` writes the unwrapped value. Both work for primitives, complex types, arrays, and pooled (where the pooled inlet returns a `dict[source_id, value]`).

**Connection-state checking.** Use `self.ports['id'].is_linked()` — returns `True` when at least one edge is linked to the port.

**Underlying field access.** `port.data` returns the port's [`DataField`](../reference/api/DataField.md) — the typed storage behind the port. Compound shapes expose shape-specific helpers on it (`get_values_list()`, `get_source_ids()` for pooled; `get_item()`, `len()` for array). `port.stored_type` is a shortcut for the [`IType`](../reference/api/IType.md) the field actually stores.

**Pooled access helpers.** A pooled inlet's value is a `dict[node_id, value]`. The underlying field also exposes:

```python
inlet = self.ports['values']
inlet.data.get_values_list()   # [v1, v2, v3]
inlet.data.get_source_ids()    # ['node_a', 'node_b', 'node_c']
```

**Folds.** `with self.fold(label, ...)` organises ports into a collapsible UI container without touching the worker contract — the author supplies only a name; the framework mints the container port itself. Explained further below and in [`BaseNode.fold`](../reference/api/BaseNode.md#fold).

### Folds

A fold is a real port, as any inlet or outlet is: it holds the open/closed
state, serializes with the graph, and parents its children through
`parent_fold`. Unlike a hand-declared port, the author supplies only a
label — the framework mints a pin-less, widget-less [`FOLD`](../reference/api/types.md#fold) port, whose header
carries a disclosure triangle, the label, and a checkbox showing the same
open/closed boolean:

```python
with self.fold('Solver'):
    self.add(INT.as_config('substeps', default=10))
    self.add(INT.as_config('iterations', default=1))
```

While closed, child ports are hidden but their edges survive, drawn to a
pin in the node card header (see `iter_hidden_connected_ports`). `default=`
sets the starting open/closed state, and `on_change=` names a method to call
when the user folds or unfolds — the same reconfigure hook a config port
uses:

```python
with self.fold('Advanced', default=False):
    self.add(FLOAT.as_config('epsilon', default=1e-6))

with self.fold('Custom Name', on_change='hb_change'):
    self.add(STRING.as_config('name', default='my_callback'))
```

`description=` replaces the default line under the label in the header's hover
tooltip, which appears when the pointer crosses the disclosure triangle:

```python
with self.fold('Solver', description='How the solver steps through time.'):
    self.add(INT.as_config('substeps', default=10))
```

**One direction per fold.** Every port added inside one fold must share the
same [`PortType`](../reference/api/PortType.md) (inlet, outlet, or config) — a skin renders each direction in
its own lane, so a fold spanning two would need its header drawn twice.
Mixing raises `ValueError` at declaration time, from `init()`.

**A fold holds ports, not other folds.** Folds are one level deep; declaring
one inside another raises `ValueError`, like the two errors above. Use sibling
folds instead:

```python
with self.fold('Solver'):
    self.add(FLOAT.as_config('substeps', default=10.0))

with self.fold('Interpolation Range'):
    self.add(FLOAT.as_config('begin', default=0.0))
    self.add(FLOAT.as_config('end', default=1.0))
```

Label a fold as a section name ("Custom Name"), not as an imperative ("Use
Custom Name") — it names what is inside, and the user opens it rather than
deciding something.

`fold()` replaces the older `group()` (which required importing `GROUP` and
choosing a widget) and `section()` (which had no adopters in this repo).
See [ADR 0035](../adr/0035-fold-replaces-group-and-section.md).

### Companions

`owner=` names the grown port a port exists for, such as the `Gain` an
audio mixer adds beside each input it grows. The port then goes with its
owner wherever the owner is removed, and the user cannot remove it alone:

```python
self.add(FLOAT.as_inlet(f"gain_{index}", origin=PortOrigin.RESOLVED, owner=f"in_{index}"))
```

`owner` is about lifetime and `parent_fold` about layout, so the two combine
freely: a companion may sit in any fold, and a fold made with
`origin=PortOrigin.RESOLVED` is removed once its last companion goes. See
**Companion port** in the [glossary](../reference/glossary.md) and
[node canon](../components/nodes/node-canon.md#ports-that-come-with-a-grown-port).

### Ordering

[`DataPort.order`](../reference/api/DataPort.md#order) is the sort key every card and panel renders by. It defaults
to the order `init()` adds the ports in, so a node's declaration is its
starting arrangement.

The graph user may override it by dragging a port in the **Properties → Ports**
panel. Each direction lane, and each fold within it, is its own drag group: a
port cannot be dragged into another lane or out of its fold. The new order is
persisted with the graph, and a promoted port's order is stored on its
promotion record rather than in the node's ports block.

The user's order wins over the author's. A node that reconfigures itself
through `rejig()` keeps whatever arrangement the user set, and a port added in
a new version of a library appends rather than landing at its declared
position — so reordering a node's `init()` calls does not move ports on graphs
already saved.

Reordering is one undo step per drop.

### Hiding a port

The graph user may hide a port's whole row on the node card (pin, label and
widget) with **Hide pin** in the pin's right-click menu, or with the eye in the
**Properties → Ports** panel, which is also where a hidden port is shown again.
The choice is [`DataPort.hidden`](../reference/api/DataPort.md#hidden), saved with the port, and each hide or show is
one undo step that marks the graph unsaved. A hidden port with an edge keeps its
pin in the stack near the node title, the same way a collapsed fold's linked
ports do, so the edge keeps an endpoint. The node itself is unaffected: a hidden
port still takes and gives values.

A port promoted from a setting is not hidden this way. Promotion is what puts the
setting on the card, so demoting it is how it leaves; the Ports panel shows its
eye greyed out, and the pin menu offers no Hide pin. A fold has no eye either.

### Swinglets

A swinglet is a port that may be either end of an edge, on any wire type: `T.as_swinglet(id, **kwargs)`. A link can leave it or arrive at it, so a card needs one pin where an inlet/outlet pair would need two. Compound and wrapper types are subscripted first (`ARRAY[FLOAT].as_swinglet('numbers')`); a pooled type refuses it. `as_swinglet` defaults to `store_strategy = HAS_WIDGET | NODE_SET` and `show_widget = NOT_LINKED`; a type's own declaration wins. The design is in [ADR 0048](../adr/0048-swinglets.md).

```python
self.add(FLOAT.as_swinglet("value", default=0.0))
```

**Four value rules.**

1. **An arriving value stops.** What an edge writes is stored as the port's linked value and goes no further, as at an inlet.
2. **`out()` passes on.** `self.out("value", x)` writes the node's own value and sends it down every edge that leaves the port, as at an outlet. `out()` refuses only a pure inlet; configs and swinglets are accepted.
3. **A pipe reads the own value.** The edges that leave a swinglet carry what the node wrote, never what arrived.
4. **An unfed swinglet reads its own last write** when its node next runs. A data node runs only when one of its ports is dirty, and its own `out()` dirties nothing, so it re-reads its write when it runs again for another reason (a widget edit, another port changing). A control node runs every time control reaches it.

The node's write replaces the widget value, and is saved when the `store_strategy` includes `NODE_SET`. After the feeding edge goes, the node continues from its last output.

**One pattern, from those rules.** `self.out("x", self.value("x") + 1)` counts up: `value("x")` reads the own last write (rule 4), and `out()` stores and passes it on (rule 2). On a control node it counts once per pass; on a data node, once per run.

**`on_change` for input only.** `on_change` fires for edge, widget and setting writes, on inlets, swinglets and configs. The node's own `out()` never fires it, so a swinglet's `on_change` reacts only to what arrives (rule 1).

**Link ceilings per end.** A port holds an incoming and an outgoing `LinkSet` (`port.incoming`, `port.outgoing`), each with its own ceiling:

| End | Takes many edges |
|---|---|
| Outgoing | Always, unless the wire role is `SEQUENCE` |
| Incoming | For `SEQUENCE` and `VISUAL` wires; otherwise only if the field keeps one value per source (pooled) |

`single_link=True` narrows both ends to one. `port.takes_many_links` reads the outgoing set for an outlet and the incoming set for any other port. Between two pins only one edge may exist, in either direction, on every wire.

## 4. Live examples from the codebase

### Port shapes — declaration

Source: `barn/haybale-testing/haybale_testing/nodes/testbed/edge_link_probe.py`

`EdgeLinkProbeNode` exercises every port shape in `init()`: primitive inlets and outlets, `ARRAY[T]` outlets, `POOLED[T]` inlets, and [`EXEC`](../reference/api/types.md#exec) for control flow. It is purpose-built as a connection testbed, so its `worker` is intentionally empty:

```python
--8<-- "barn/haybale-testing/haybale_testing/nodes/testbed/edge_link_probe.py:edge_link_probe_node"
```

from: `EdgeLinkProbeNode` — registry_key: `haybale-testing:node:EdgeLinkProbeNode`

What this example covers for port shapes:

| Concept | Where it shows up |
|---|---|
| Primitive inlet / outlet | `TEST_BOOL`, `TEST_INT`, `TEST_FLOAT`, `TEST_STRING` |
| Derived type inlet (hierarchy) | `TEST_TEMPERATURE` — subtype of `TEST_FLOAT` |
| `POOLED[T].as_inlet(...)` (inlet-only) | `pooled_bool_inlet`, `pooled_int_inlet`, etc. |
| `ARRAY[T].as_outlet(...)` | `array_bool_outlet`, `array_int_outlet`, etc. |
| `POOLED[ARRAY[T]].as_inlet(...)` | `pooled_array_string_inlet` — nested shapes |
| [`EXEC`](../reference/api/types.md#exec) inlet + outlet | `execute_inlet`, `execute_out` |
| [`CALLBACK`](../reference/api/types.md#callback) inlet + outlet | `callback_inlet`, `callback_outlet` |

### Pooled worker access

Source: `barn/haybale-testing/haybale_testing/nodes/testbed/callback_emit_probe.py`

`CallbackEmitProbeNode` shows how a pooled inlet is consumed in a worker: the value arrives as a `dict`, iterated to dispatch to multiple listeners. It also demonstrates `on_change` on a pooled inlet, `post_init()` for non-serializable state, and `fold()` for a collapsible config section:

```python
--8<-- "barn/haybale-testing/haybale_testing/nodes/testbed/callback_emit_probe.py:callback_emit_probe_node"
```

from: `CallbackEmitProbeNode` — registry_key: `haybale-testing:node:CallbackEmitProbeNode`

What this example covers for worker access:

| Concept | Where it shows up |
|---|---|
| `POOLED[CALLBACK].as_inlet(...)` | `edge_callback` — collects multiple listener IDs |
| Pooled value arrives as `dict` in worker | `edge_callbacks` parameter, iterated with `.values()` |
| `on_change='printout'` on a pooled inlet | called when connections change |
| `fold(...)` collapsible config section | `Custom Name` fold with `custom_callback_name` |
| `STRING.as_config(...)` inside a fold | `custom_callback_name` — panel-only, no canvas pin |
| `post_init()` for non-serializable state | `self.callback_index = 0` |
| Worker named parameter binding | `custom_name`, `sequential_mode`, `edge_callbacks`, etc. |
| `context.emit_callback(event_name=..., payload=...)` | dispatches to one listener by name (custom name, sequential mode) |
| `context.emit_callback(event_name=[...], payload=..., backlog=self.backlog)` | one emit to every listener, so pooled ones share it; the [`BacklogSettings`](../reference/api/BacklogSettings.md) bag holds what waits ([callbacks §2.5](../architecture/execution/callbacks/callbacks-arch.md#25-delivery-every-or-pooled)) |

For declarative settings instead of config ports, see [components/settings](../components/settings/setting-canon.md). For the lifecycle hooks that surround `worker()` (`init`, `post_init`, `on_validate`, etc.), see [components/nodes](../components/nodes/node-canon.md). For the dynamic `rejig()` pattern that adds and removes ports based on a config value, see [components/nodes](../components/nodes/node-canon.md#changing-ports-at-runtime).

---

## Quick reference

### Port creation

```python
# Single primitive
FLOAT.as_inlet('threshold', default=0.5)
FLOAT.as_outlet('result')

# Complex type
MeshData.as_inlet('mesh', default={'vertices': [], 'faces': []})
MeshData.as_outlet('combined')

# Array (one connection, list of typed values)
ARRAY[FLOAT].as_inlet('weights', default={'value': [1.0, 1.0]})
ARRAY[FLOAT].as_outlet('filtered')

# Pooled (inlet only, multiple connections)
POOLED[FLOAT].as_inlet('values')

# Swinglet (either end of an edge)
FLOAT.as_swinglet('value', default=0.0)

# Config (no pin on canvas, panel-only)
STRING.as_config('mode', default='int')
```

### Worker access

```python
# Read (always unwrapped)
v = self.value('inlet_id')

# Write (always unwrapped)
self.out('outlet_id', v)

# Connection check
if self.ports['inlet_id'].is_linked():
    ...

# Pooled helpers
inlet = self.ports['pooled_id']
inlet.data.get_values_list()   # [v1, v2, v3]
inlet.data.get_source_ids()    # ['n1', 'n2', 'n3']

# Array helpers
inlet = self.ports['array_id']
item = inlet.data.get_item(0)
length = len(inlet.data)
```

### Common pitfalls

| Symptom | Cause | Fix |
|---|---|---|
| `KeyError: 'my_port'` from `self.value()` | Port ID typo or mismatch with `init()` | Match the IDs exactly; they are case-sensitive |
| `POOLED[T].as_outlet(...)` raises | Pooled is inlet-only by design | Use `ARRAY[T].as_outlet` for fan-out |
| Array outlet won't connect to single-value inlet | Type-mismatch on container shape | Use matching shape (both array, or both single) |
| Worker parameter is `None` when expected to be bound | Parameter name doesn't match inlet ID | Check spelling; or use `self.value(id)` for dynamic access |
