---
serve: product
status: current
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

A **port** is a typed, directional connection point on a node: a pin on the canvas, a
value the worker reads or writes, a field saved with the graph. You declare a node's
ports in `init()`: a datatype builds a port spec, and
[`BaseNode.add`](../reference/api/BaseNode.md#add) turns it into a live
[`DataPort`](../reference/api/DataPort.md) with the
[`DataField`](../reference/api/DataField.md) that holds its value.

```python
self.add(FLOAT.as_inlet("value", default=0.0))
self.add(FLOAT.as_outlet("result"))
```

What datatypes exist and how to define one: [datatypes](../components/datatypes/datatype-canon.md).
The widget a port shows: [widgets](../components/widgets/widget-canon.md). The node
lifecycle around the worker: [nodes](../components/nodes/node-canon.md). How edges carry
values between ports: [edges](../architecture/execution/edges/edges-arch.md).

## Declaring a port

Every datatype has the same four factories; each takes a port id, unique within the node,
and keywords that override the type's defaults (label, default, widget, callbacks,
storage, …), listed on [`IType.as_inlet`](../reference/api/IType.md#as_inlet).

| Factory | The port | Pin on the canvas |
|---|---|---|
| [`as_inlet`](../reference/api/IType.md#as_inlet) | receives data or control | yes |
| [`as_outlet`](../reference/api/IType.md#as_outlet) | emits data or control; takes no `on_change`, since only the node writes it | yes |
| [`as_swinglet`](../reference/api/IType.md#as_swinglet) | may be either end of an edge ([Swinglets](#swinglets)) | yes |
| [`as_config`](../reference/api/IType.md#as_config) | a knob in the property panel: a mode, a preset | no |

**Three shapes per type.** A single value, an array (one edge, a list of values), and a
pooled inlet (many edges, one value per edge). Array and pooled are haybale-core's
compound types, subscripted first:

```python
FLOAT.as_inlet("threshold", default=0.5)
ARRAY[FLOAT].as_inlet("numbers", default={"value": [1.0, 2.0, 3.0]})
POOLED[FLOAT].as_inlet("values")
```

A pooled port is inlet-only: `POOLED[T].as_outlet(...)` raises; fan out with an array
outlet instead.

**The widget follows the link.** [`ShowWidgetStrategy`](../reference/api/ShowWidgetStrategy.md)
decides whether a port's widget shows on the card, linked or not. The defaults per
direction (an inlet's widget hides while an edge feeds it, an outlet shows none, a config
always shows) let one type carry one widget for every direction; pass `show_widget=` to
override one port ([ADR 0003](../adr/0003-show-widget-strategy.md)).

**Reacting to a value.** `on_change=` names a node method called when a value arrives at
the port. Pointing it at a reconfigure method lets a config port rebuild the node's other
ports: [changing ports at runtime](../components/nodes/node-canon.md#changing-ports-at-runtime).

**What makes a data node run again.** An edge's write to an inlet, or a write by the
inlet's widget or [`post_value()`](../reference/api/BaseNode.md#post_value) when the
inlet has no `on_change`. A write to a config port, and an own write to an inlet with
`on_change` (the handler runs instead), leave the node's last result as it is
([the rule](../components/nodes/node-canon.md#rules)).

## Describing a port

A port's description is what a user reads on its pin's hover tip, in the Ports panel and
on the node's page, and what an agent reads before it wires the port. Without
`description=` a port takes its type's ("Text data", "Whole number"), which every port of
that type repeats and which says nothing about this node.

- **Every port a node declares has a description of its own**, ports added at runtime
  included: never empty, never its type's default.
- **It says what the value means on this node:** the meaning and, where they apply, the
  unit, the range and what empty, `None` or 0 means. An EXEC inlet says what running it
  does, an EXEC outlet when it fires; a callback port what it connects to.
- **One short sentence in sentence case, no final period**, about 80 characters at most for
  an inlet or outlet; a config port may take more. A longer explanation goes in the node's
  docstring.

```python
self.add(EXEC.as_inlet("exec", description="Writes the image to the path"))
self.add(FLOAT.as_inlet("threshold", default=0.5, description="Smallest score kept, from 0 to 1"))
self.add(EXEC.as_outlet("done", description="Fires once the file is written"))
```

A progress bar's port, which [`ProgressSettings`](../reference/api/ProgressSettings.md)
adds, comes with a description that names the bar; give `progress_field()` a
`description=` only to say more.

**The check.** The coverage report at the end of every `haywire docs` run lists, one line
per node or macro, the ports without a description of their own, hidden ones included. It
is a report and never fails a run; a library in `[tool.haywire.docs].coverage_exempt`
reports none, and neither does a node template:

```text
haybale-core:node:PrintNode: ports without a description of their own: `exec`, `done`, `message`
```

## In the worker

```python
def worker(self, context: ExecutionContext, value: float, name: str = "default"):
    # a parameter named after an inlet receives its value
    threshold = self.value("threshold")      # any port, by id
    if self.ports["optional_input"].is_linked():
        ...
    self.out("result", value * 2.0)
```

[`BaseNode.value`](../reference/api/BaseNode.md#value) and
[`BaseNode.out`](../reference/api/BaseNode.md#out) take and give values unwrapped, in
every shape: a pooled inlet reads as a dict keyed by the id of each feeding edge, an array as a list. [`DataPort.is_linked`](../reference/api/DataPort.md#is_linked) says whether an
edge holds the port, and [`DataPort.data`](../reference/api/DataPort.md#data) is the field
behind it.

## Arranging ports

### Folds

[`BaseNode.fold`](../reference/api/BaseNode.md#fold) groups the ports added inside it
under a header the user opens and closes, without changing the worker:

```python
with self.fold("Solver"):
    self.add(INT.as_config("substeps", default=10))
    self.add(INT.as_config("iterations", default=1))
```

The fold is itself a port ([`FOLD`](../reference/api/types.md#fold)) whose value is the
open state, saved with the graph. Its ports share one direction, and folds do not nest.
While a fold is closed, its linked ports keep their edges, drawn to pins near the node
title ([ADR 0035](../adr/0035-fold-replaces-group-and-section.md)).

### Companions

`owner=` names the grown port a port exists for, such as the gain an audio mixer adds
beside each input it grows. The companion goes when its owner goes, and the user cannot
remove it alone ([`DataPort.owner`](../reference/api/DataPort.md#owner)):

```python
self.add(FLOAT.as_inlet(f"gain_{index}", origin=PortOrigin.RESOLVED, owner=f"in_{index}"))
```

Ownership is lifetime, a fold is layout: a companion may sit in any fold. See *Companion
port* in the [glossary](../reference/glossary.md) and the
[node canon](../components/nodes/node-canon.md#ports-that-come-with-a-grown-port).

### Order

Ports show in the order `init()` adds them. The user may drag a port within its lane and
fold in **Properties → Ports**, one undo step per drop; the user's order is saved with the
graph and wins over the author's, so reordering `init()` moves no port on a saved graph
([`DataPort.order`](../reference/api/DataPort.md#order)).

### Hiding a port

The user hides a port's row (pin, label and widget) with **Hide pin** in the pin's menu
or the eye in **Properties → Ports**, where it is shown again; each is one undo step. A
hidden port still takes and gives values, and one with an edge keeps a pin near the node
title. A port promoted from a setting leaves the card by being demoted, and a fold by
being closed, so neither has an eye
([`DataPort.hidden`](../reference/api/DataPort.md#hidden),
[`BaseNode.set_port_hidden`](../reference/api/BaseNode.md#set_port_hidden)).

## Swinglets

A swinglet is a port that may be either end of an edge, on any wire type, so a card needs
one pin where an inlet and an outlet would need two
([ADR 0105](../adr/0105-how-an-edge-carries-a-value-to-a-port.md)):

```python
self.add(FLOAT.as_swinglet("value", default=0.0))
```

What arrives through an edge stops at the swinglet; only the node's own `out()` passes on
to the edges that leave it, and an unfed swinglet reads its own last write. The rules are
on [`IType.as_swinglet`](../reference/api/IType.md#as_swinglet). From them,
`self.out("x", self.value("x") + 1)` counts up: once per pass on a control node, once per
run on a data node.

**How many edges a port takes** depends on the end and the wire:
[`DataPort.takes_many_links`](../reference/api/DataPort.md#takes_many_links).
`single_link=True` narrows a port to one.

## Examples

### Every port shape

Source: `barn/haybale-testing/haybale_testing/nodes/testbed/edge_link_probe.py`

A connection testbed: primitive and derived-type inlets and outlets, array outlets,
pooled inlets (also of arrays), and [`EXEC`](../reference/api/types.md#exec) and
[`CALLBACK`](../reference/api/types.md#callback) pins. Its worker is empty.

```python
--8<-- "barn/haybale-testing/haybale_testing/nodes/testbed/edge_link_probe.py:edge_link_probe_node"
```

from: `EdgeLinkProbeNode` — registry_key: `haybale-testing:node:EdgeLinkProbeNode`

### A pooled inlet in the worker

Source: `barn/haybale-testing/haybale_testing/nodes/testbed/callback_emit_probe.py`

The pooled callback inlet arrives as a dict, one listener per edge; the node calls them
by name, or all at once with
[`ExecutionContext.emit_callback`](../reference/api/ExecutionContext.md#emit_callback),
so pooled listeners share one emit and the
[`BacklogSettings`](../reference/api/BacklogSettings.md) bag holds what waits
([callbacks](../architecture/execution/callbacks/callbacks-arch.md#delivery-every-or-pooled)).
It also folds a config port and sets up its state in
[`BaseNode.post_init`](../reference/api/BaseNode.md#post_init).

```python
--8<-- "barn/haybale-testing/haybale_testing/nodes/testbed/callback_emit_probe.py:callback_emit_probe_node"
```

from: `CallbackEmitProbeNode` — registry_key: `haybale-testing:node:CallbackEmitProbeNode`

Declarative settings instead of config ports: [settings](../components/settings/setting-canon.md).

## Pitfalls

| Symptom | Cause | Fix |
|---|---|---|
| `KeyError` from `self.value()` | the id differs from the one `init()` declared | ids are case-sensitive; match them exactly |
| `POOLED[T].as_outlet(...)` raises | pooled is inlet-only | fan out with `ARRAY[T].as_outlet` |
| an array outlet does not connect to a single-value inlet | the shapes differ | connect array to array, single to single |
| a worker parameter keeps its default, or the node fails with `ValueError` | its name matches no inlet id ([`BaseNode.worker`](../reference/api/BaseNode.md#worker)) | fix the name, or read `self.value(id)` |
