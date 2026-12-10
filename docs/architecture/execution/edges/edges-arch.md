---
status: current
doc_template: system-reference
scope: What an edge is and how it carries a value — wire types, the edge wrapper's build and link lifecycle, the link ceiling, displacement and re-enablement, adapter chains, eager and lazy propagation, the deferred on_change, drain inlets
see-also:
  - ../../../guides/ports.md
  - ../../../components/adapters/adapter-canon.md
  - ../callbacks/callbacks-arch.md
  - ../../hot-reload/hot-reload-arch.md
  - ../../../reference/glossary.md
---

# Edges — Architecture

An **edge** connects an outlet to an inlet. What it does is decided by its **wire type**,
which it takes from its ports: a data wire carries values, a control wire the order of
execution, a callback wire a subscription, and a visual wire is only drawn
([ADR 0042](../../../adr/0042-wire-types-replace-flowtype.md)). An **edge wrapper** owns each
edge: it builds it, links it at both ports, and keeps it in the graph when it cannot work,
drawn invalid, so a user's wiring is never dropped behind their back.

## Parts

| Part | Responsibility |
|---|---|
| Edge | The saved connection: its two ends, the propagation the user chose, its style values. |
| Edge wrapper | Builds the edge (checks its ends and wire keys, fits its propagation, binds its style, builds and tests its adapter chain) and owns its link, unlink and detach. |
| Link set | One end of a port: the **linked** edges, which are active, and **all** edges at that end, displaced ones included, so one can take over later. |
| Wire type | [`WireType`](../../../reference/api/WireType.md): the [role](../../../reference/api/WireRole.md), the propagation modes allowed, the pin kind and the style bag. Core's are [`DataWire`](../../../reference/api/DataWire.md), [`ControlWire`](../../../reference/api/ControlWire.md) and [`CallbackWire`](../../../reference/api/CallbackWire.md). |
| Adapter chain | Converts the outlet's type to the inlet's, from registered [adapters](../../../reference/api/BaseAdapter.md) ([adapter canon](../../../components/adapters/adapter-canon.md)). |
| Pipes | An outlet's transport: one pipe per valid edge, which pushes a written value (eager) or marks the inlet to pull it when its node runs (lazy). |
| Port | [`DataPort`](../../../reference/api/DataPort.md): its link ceiling, and what a write to it fires ([ports guide](../../../guides/ports.md)). |

## Invariants

**Connecting.**

- The wire type comes from the ports and is never saved. Two pins connect only when their
  wire keys match; a bare `ADD` slot matches any other pin. An edge never joins a node to
  itself. A failing edge is never rewritten.
- Each port end has a **link ceiling** derived from its wire role and its field's storage:
  outlets take many edges except a control outlet, inlets take one except a control or
  visual inlet and a pooled one. A port can only narrow it, with `single_link`
  ([ADR 0044](../../../adr/0044-link-ceiling.md)).
- Only a valid edge, built and linked at both ends, carries values. An edge that fails stays
  in the graph, drawn invalid, and delivers nothing.
- A new edge on a full end **displaces** the active one, which is kept. When an active edge
  is deleted or stops working, the oldest displaced edge that still works takes over
  ([ADR 0105](../../../adr/0105-a-displaced-edge-is-kept-and-can-take-over.md)).
- When an inlet loses its last edge and nothing takes over, it shows its own value again
  ([ADR 0040](../../../adr/0040-unlinking-reveals-the-own-value.md)).

**Carrying values.**

- Propagation is chosen per edge: **eager** pushes a written value at once, **lazy** only
  marks the inlet and the node pulls the outlet's current value when it runs. A wire type
  may lock it (a callback edge has none), an edge out of a promoted outlet is locked lazy,
  and one into a drain inlet eager, so an edge from a promoted outlet into a drain inlet is
  invalid. A lock is never read from a saved graph ([ADR 0039](../../../adr/0039-propagation-mode-replaces-is-lazy.md)).
- An edge's write never fires the inlet's `on_change` at write time: it fires once, just
  before the node validates and its worker runs, however many edges wrote. An **immediate** inlet (a callback
  wire) is the exception: it fires at once, once per change, and a loop of immediate edges
  ends after one pass ([ADR 0046](../../../adr/0046-callback-absence-and-immediate-guards.md)).
- A newly linked or rebuilt edge delivers the outlet's current value without any node
  running, except into a **drain inlet**, which keeps every value its edge writes, in order,
  until its node takes them as [`Drained`](../../../reference/api/Drained.md).
- An outlet that holds nothing passes absence only to an inlet that can hold it; any other
  keeps its last value ([ADR 0033](../../../adr/0033-absence-is-a-type.md)).
- A type passes to its own base type unchanged; anything else needs the shortest chain of
  registered adapters, and a scalar and a compound type never connect.

**Saving and reloading.**

- An edge saves its ends, its propagation and its style values, never its wire type or a
  lock ([ADR 0047](../../../adr/0047-edge-settings.md)). A style change is an unsaved change.
- A reloaded node gets new port objects; its edges are rebuilt in the same validation batch
  and link to them.

## Decisions

[0033](../../../adr/0033-absence-is-a-type.md),
[0039](../../../adr/0039-propagation-mode-replaces-is-lazy.md),
[0040](../../../adr/0040-unlinking-reveals-the-own-value.md),
[0042](../../../adr/0042-wire-types-replace-flowtype.md),
[0044](../../../adr/0044-link-ceiling.md),
[0045](../../../adr/0045-edge-appearance.md),
[0046](../../../adr/0046-callback-absence-and-immediate-guards.md),
[0047](../../../adr/0047-edge-settings.md),
[0048](../../../adr/0048-swinglets.md) (a swinglet holds edges at both ends),
[0105](../../../adr/0105-a-displaced-edge-is-kept-and-can-take-over.md) (displaced edges are kept).
API: [`DataPort`](../../../reference/api/DataPort.md),
[`DataField`](../../../reference/api/DataField.md),
[`EdgeSettings`](../../../reference/api/EdgeSettings.md),
[`AdapterRegistry`](../../../reference/api/AdapterRegistry.md).
