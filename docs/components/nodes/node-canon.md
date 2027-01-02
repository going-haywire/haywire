---
serve: product
status: current
doc_template: canonical-example
scope: Read when writing or changing a node — BaseNode, @node, lifecycle hooks, the worker, dynamic reconfiguration
see-also:
  - ../../guides/ports.md
  - ../datatypes/datatype-canon.md
  - ../settings/setting-canon.md
  - ../../guides/node-roles.md
  - ../../architecture/execution/execution-arch.md
  - ../../reference/glossary.md
  - ../../reference/component-naming.md
---

# Node — Canonical Example

A **node** is one step of a graph: a card on the canvas whose pins are its **ports**.
Inlets receive values, outlets send them, and the **worker** computes the outlets from
the inlets. You write a node class whenever a graph needs a step no library offers.
You write it in a library ([haybale](../../haybale/haybale-canon.md)); the New Node
wizard (canvas right-click, then the new-node icon) copies a template into one.

## The contract

| You write | What it is | Contract |
|---|---|---|
| the decorator | the node's name, menu entry and role | [`@node`](../../reference/api/node.md) |
| the class | one kind of node; each node on a canvas is a placed instance | [`BaseNode`](../../reference/api/BaseNode.md) |
| `init()` | declares the ports, with `self.add(...)` | [`BaseNode.init`](../../reference/api/BaseNode.md#init), [`as_inlet`](../../reference/api/IType.md#as_inlet), [ports](../../guides/ports.md) |
| `worker()` | the computation: inlets in by name, outlets out with `self.out()` | [`BaseNode.worker`](../../reference/api/BaseNode.md#worker), [`BaseNode.out`](../../reference/api/BaseNode.md#out) |
| lifecycle hooks | setup and release around runs | [`post_init`](../../reference/api/BaseNode.md#post_init), [`on_startup`](../../reference/api/BaseNode.md#on_startup), [`on_shutdown`](../../reference/api/BaseNode.md#on_shutdown), [`on_teardown`](../../reference/api/BaseNode.md#on_teardown) and the others on [`BaseNode`](../../reference/api/BaseNode.md) |
| state | what the node remembers | [`BaseNode.store`](../../reference/api/BaseNode.md#store), [`BaseNode.cache`](../../reference/api/BaseNode.md#cache), [settings](../settings/setting-canon.md) |
| port changes while placed | replace some ports, keep their edges | [`BaseNode.rejig`](../../reference/api/BaseNode.md#rejig), [`PortOrigin`](../../reference/api/PortOrigin.md) |

A node with only data ports is a **data node**: pulled, it runs when a node downstream
needs its output and an input changed. A node with an [`EXEC`](../../reference/api/types.md#exec)
inlet and outlet is a **control node**: it runs when control reaches it, and its worker
returns the outlet to continue through. Every role, worked through:
[node roles](../../guides/node-roles.md). How the engine runs a worker:
[execution](../../architecture/execution/execution-arch.md).

## Examples

### A complete node

```python
--8<-- "barn/haybale-example/haybale_example/nodes/math_operation.py:math_operation_node"
```

from: `MathOperationNode` — registry_key: `haybale-example:node:MathOperationNode`

A worker parameter named like an inlet receives that inlet's value, unwrapped; most nodes
override `init()` and `worker()` and nothing else. `tests/core/test_graph/test_editor_value_steps.py`
runs it in a graph.

### Changing ports at runtime

```python
--8<-- "barn/haybale-testing/haybale_testing/nodes/testbed/dynamic_port_probe.py:dynamic_port_probe_node"
```

from: `DynamicPortProbeNode` — registry_key: `haybale-testing:node:DynamicPortProbeNode`

Changing `port_count` calls `hb_reconfigure`, which re-adds the `dynamic_` ports inside
`rejig()`: a flagged port not re-added is destroyed, one re-added under its id keeps its
edges. `tests/ui/harness/test_graph_dynamic_ports.py` checks an edge through such a
change.

### Ports that come with a grown port

A bare [`ADD`](../../reference/api/types.md#add) port is a growing slot: an edge dropped
on it becomes a port of the edge's type, and a new slot appears
([ADR 0034](../../adr/0034-add-is-a-type.md)). A node can give each grown port
companions, which go and come back with it:

```python
--8<-- "barn/haybale-testing/haybale_testing/nodes/testbed/add_port_probe.py:companion"
```

A node that keeps its own record of grown ports updates it when the user removes one, and
undo hands back what it returned ([ADR 0082](../../adr/0082-a-removed-pin-reaches-its-node-through-the-undo-step.md)):

```python
--8<-- "barn/haybale-testing/haybale_testing/nodes/testbed/add_port_probe.py:pin-hooks"
```

from: `AddPortProbeNode` — registry_key: `haybale-testing:node:AddPortProbeNode`

`tests/core/test_undo/test_remove_pin_hooks.py` checks the hooks and the companions
through removal, undo and redo.

### A node template

A node with `template=True` is a starting point the New Node wizard copies into a
library; the copy is new code that never follows its template. The wizard lists the
templates by library:

| Template | Library | Starts | File |
|---|---|---|---|
| Data Node | Builtin | a data node: one number in, one number out | `packages/haywire-core/src/haywire/barn/builtin/nodes/templates/data_node.py` |
| Control Node | Builtin | a control node: an `EXEC` inlet and outlet, one number through | `packages/haywire-core/src/haywire/barn/builtin/nodes/templates/control_node.py` |
| Emitter Node | Core | a control node that triggers the flows of the listeners linked to its pooled `CALLBACK` inlet ([callbacks](../../architecture/execution/callbacks/callbacks-arch.md)) | `barn/haybale-core/haybale_core/nodes/templates/emitter_node.py` |

This whole file is the builtin data template:

```python
--8<-- "packages/haywire-core/src/haywire/barn/builtin/nodes/templates/data_node.py"
```

And the control template:

```python
--8<-- "packages/haywire-core/src/haywire/barn/builtin/nodes/templates/control_node.py"
```

And the emitter template, whose copy imports haybale-core's `POOLED`, so the wizard links
haybale-core to the library it writes into:

```python
--8<-- "barn/haybale-core/haybale_core/nodes/templates/emitter_node.py"
```

`tests/core/test_authoring/test_templates_and_targets.py` checks every registered
template.

## Rules

- **Every port has a description of its own.** One short sentence on what the value means
  on this node, never empty and never its type's default; `haywire docs` lists the ports
  that have none ([describing a port](../../guides/ports.md#describing-a-port)).
- **`init()` declares ports, and only that.** It gives the same ports each time it runs
  and reads no value the user sets: on a load it runs first, and the saved node is laid
  over it ([ADR 0076](../../adr/0076-a-graph-file-stores-what-differs-from-the-code.md)).
  Objects built in code go in `post_init()`; devices, files and models in
  `on_startup()`, released in `on_shutdown()`.
- **Nothing the node relies on lives only in a plain attribute.** Save, copy, undo of a
  delete and a rebuild recreate the node from its ports, settings and `self.store`; an
  attribute set in `worker()` is gone in the copy, which then behaves differently.
- **A copy gets a new node id.** Store no node ids, your own included, where a pasted
  copy would keep pointing at the original.
- **The worker tolerates one extra run.** A data node runs once after it is created,
  loaded, pasted or rebuilt, whatever its inputs
  ([ADR 0070](../../adr/0070-a-data-node-runs-at-least-once-per-instance.md)). A node
  whose outlet hands out something it releases calls
  [`run_again()`](../../reference/api/BaseNode.md#run_again).
- **A data node runs again only for a dirty port.** An edge's write to an inlet makes the
  port dirty, and so does an own write to an inlet with no `on_change` (its widget,
  [`post_value()`](../../reference/api/BaseNode.md#post_value)) while no edge feeds it.
  Nothing else does: not a write to a setting (its panel row, the widget of an inlet
  promoted from it, a reset, code), not a write to a config port, and not an own write to
  an inlet with `on_change`, whose handler runs at once instead. Until a port is dirty the
  node keeps its last result, so one whose worker reads such a value calls
  [`run_again()`](../../reference/api/BaseNode.md#run_again) when the value changes, as
  the [settings example](../settings/setting-canon.md#a-nodes-settings) does.
- **Never change a value on an outlet in place.** It crosses to other execution groups as
  it is; write a new one. State a handler or an owned thread shares with `worker()`
  takes the node's own lock, and an owned thread writes ports only with
  [`post_value()`](../../reference/api/BaseNode.md#post_value)
  ([ADR 0064](../../adr/0064-flows-that-share-a-node-share-a-runner.md)).
- **Import another library's types inside `init()`.** The module then imports, and the
  node registers, without that library; the failure shows on the placed node instead.
- **Prefix your own methods and attributes** with `hb_`, so a future framework name
  cannot collide with them.
- **Redraw only for state the widgets read.** Writing an appearance field of
  `self.props` redraws on its own; call
  [`redraw()`](../../reference/api/NodeWrapper.md#redraw) when state your widgets read
  as they are built changes, and never every frame
  ([#309](https://github.com/going-haywire/haywire/issues/309)).
- **Pin hooks change state, not ports.** `on_pin_removed()` and `on_pin_restored()`
  change the node's state and port values only; ports that must go with a grown port are
  its companions.
- **Name the class once.** Renaming a node class or moving it to another library turns
  its saved nodes into stand-ins. Name it by
  [component naming](../../reference/component-naming.md) from the start: its label plus
  `Node`.

### What a saved graph picks up when you change a node

A checklist for a change to a node that users already have in saved graphs.

**Nothing to do: saved nodes follow the change.**

| You change | What a saved node does |
|---|---|
| `worker`, `post_init`, or a callback that adds no ports | runs the new code |
| `init()`: a port's label, description, widget or default | shows it; a value the user set stays |
| `init()`: a port added | gets the port |
| `init()`: a port removed | loses the port, with its value and its edges |
| A settings field added, or its label, widget or default changed | shows it; a value the user set stays |
| A settings field removed | drops the saved value |
| A type's colour, widget or default | shows it |

**Nothing to do, but the user may be asked.** The node is rebuilt fresh, shows an amber
badge and keeps its previous setup for **Restore**
([ADR 0078](../../adr/0078-a-node-follows-its-changed-code-where-nothing-conflicts.md),
[ADR 0062](../../adr/0062-a-reload-keeps-the-previous-setup.md)).

| You change | When the user is asked |
|---|---|
| `init()`: a port's type | the port holds a value the user set |
| `init()`: a field of a port | the user or the node changed the same field |
| `init()`: a port the node reshapes itself | always |

**Declare it: nothing detects these.** Add a compatibility warning in the version that
carries the change ([haybale canon](../../haybale/haybale-canon.md#compatibility-warnings));
the badge then tells users what to do, usually **Reset** and then **Restore**.

| You change | What a saved node does without a warning |
|---|---|
| Ports added outside `init()`, from a callback or a setting | keeps the ports it was saved with until the callback runs again |
| A port id renamed | has a new empty port; the old one's value and edges are gone |
| A settings field or a settings bag renamed | is at the default; the saved value is dropped without notice |
| A settings field's type | holds the old value unchecked |
| What a value means (degrees to radians) | computes with the old value |
| How a type saves its value | may fail to read the old value |

**Next in *Make a node*:** [ports](../../guides/ports.md), then
[datatypes](../datatypes/datatype-canon.md), [settings](../settings/setting-canon.md),
[widgets](../widgets/widget-canon.md) and [adapters](../adapters/adapter-canon.md).
