---
name: how-an-edge-carries-a-value-to-a-port
description: one ADR for edges and ports; a wire type with a closed role, derived and never saved, decides what connects; each port end has a derived link ceiling and a link set that keeps displaced edges to take over; a swinglet may be either end; a port keeps its own value and a linked value in front of it; an edge is lazy or eager, an edge's write defers on_change to once before the node runs, and an immediate inlet fires on change only and drops a write that closes a loop; a callback wire holds absence
status: accepted
see-also: ADR-0014, ADR-0033, ADR-0041, ADR-0043, ADR-0045, ADR-0047, ADR-0070
---

# How an edge carries a value to a port

**Context.**

- An edge connects an outlet to an inlet: a data edge carries values, a control edge the order
  of execution, a callback edge a subscription, and a visual edge is only drawn. The rules for
  what connects, how many edges a port takes, what a port shows and when its node hears of a
  value grew over six ADRs between 2026-07 and 2026-10, each partly replacing the one before.
- On 2026-12-10 (#390, #405, #408) they were merged into this one, which records the
  current rules, and deleted: 0039 (propagation), 0040 (own and linked value), 0042 (wire
  types), 0044 (link ceiling), 0046 (absence and immediate guards) and 0048 (swinglets).
  Their texts, with the history of each rule, are in git. The concept page is
  [edges](../architecture/execution/edges/edges-arch.md).

**Decision.**

*Wire types.*

- A **wire type** is a class that is never instantiated; it is compared by its id,
  `"<library>:wire:<ClassName>"`. A data type names one with `@type(wire_type=…)`; a derived
  type inherits it, a container or wrapper without one takes its element's.
- A wire type picks one of four **roles**: `DEPENDENT`, `SEQUENCE`, `IMMEDIATE`, `VISUAL`.
  Framework code branches on the role, never on which wire type it is; a new role is a
  framework change. Core's wire types are `DataWire`, `ControlWire` and `CallbackWire`.
- A port's wire type is derived from its type, an edge's from its ports; neither is passed
  or saved (config ports and folds have none).
- A wire type lists the propagation modes its edges may take (none for a callback wire),
  declares whether it `holds_absence`, and may name a style bag
  ([ADR 0047](0047-edge-settings.md)).

*Connecting.*

- Two pins connect when their **wire keys** match: equal ids, or exactly one bare `ADD`
  slot's wildcard `*` ([ADR 0043](0043-refuse-only-what-breaks.md)). A port of an open type
  (`ADD[ARRAY]`) takes the wildcard too ([ADR 0112](0112-an-open-type-takes-any-wire-and-search-follows-conversions.md)). One function,
  `wires_match`, decides it, and the canvas mirrors it.
- The formal check is positive: an edge's outlet end must be able to be an outlet and its
  inlet end an inlet. There is no table of allowed pairings.
- One edge between two pins, on every wire, in either direction; an edge never joins a node
  to itself.
- An edge that fails validation is never rewritten or dropped. It stays in the graph, drawn
  invalid, and delivers nothing; while it fails, its wire type comes from whichever end
  resolves, for drawing only. A missing port's ghost pin anchors it until the port returns.

*Link ceiling, link sets and displacement.*

- Each port end has a **link ceiling**, derived on every read from the wire role and the
  field's storage:

  | | Outgoing end | Incoming end |
  |---|---|---|
  | `DEPENDENT`, `IMMEDIATE` | many | one; many when the field keeps one value per source (pooled) |
  | `SEQUENCE` | one: the VM keeps one transition per outlet | many |
  | `VISUAL` | many | many |
  | bare `ADD` slot | many | one |

  A container's role is its element's. A port can only narrow the ceiling, with
  `single_link=True`, saved only when set. Nothing else writes a link count.
- Each port holds two **link sets**, `incoming` and `outgoing`. Each keeps its **linked**
  edges, which build pipes, and **all** edges at that end, displaced ones included.
  Pipes and control transitions read the outgoing set; take-over, revealing the own value and
  showing a widget read the incoming set.
- A new edge on a full end **displaces** the linked one, which leaves the linked tier, stays
  in the graph and is drawn invalid. An edge displaced at an inlet tells its source outlet,
  which drops its pipe; one displaced at an outlet does not tell its inlet.
- When the linked edge at an end that takes one is deleted or stops working, the **oldest
  displaced edge that still works takes over**. When none can, the inlet shows its own
  value again.

*Swinglets.*

- A **swinglet** (`PortType.SWINGLET`, declared with `as_swinglet`) may be either end of an
  edge, on any wire type; between two swinglets the direction is the drag order, and a
  reconnect keeps each end's role. It defaults to `HAS_WIDGET | NODE_SET` storage and shows
  its widget when not linked.
- What an edge writes into it is stored as the linked value, as at an inlet; the node's own
  `out()` goes to its own value and on to its outgoing edges, as at an outlet. A swinglet
  nothing feeds reads its own last write when its node next runs.
- Skins draw a swinglet once, on the inlet side; listings (Properties, Farmhand, the docs
  generator) give swinglets a group of their own.

*Two values in a port.*

- An inlet shows its **linked value** while an edge feeds it and its **own value**
  otherwise: one rule for every port, wire and propagation mode. The field keeps both, each
  with the field's checks; a write with a source (an edge) sets the linked value, any other
  write the own value. A pooled field keeps one value per source and no linked value.
- While linked, the own value is parked: no UI shows or edits it (a widget shows the linked
  value and refuses edits; a promoted setting's row is read-only), and only saving reads it.
  A write from code (a mirror sync, a reset, undo, a node) is never refused: it lands in the
  parked value with no `on_change`.
- When the last edge goes and none takes over, the linked value is dropped and the own value
  shows again. Only the own value is saved.
- A promoted port shares its setting's field ([ADR 0014](0014-promotion-as-direction.md)), so
  the setting reads the linked value while linked and saves, resets and shows its own.

*Propagation and `on_change`.*

- An edge's **propagation** is **lazy** (the inlet pulls the outlet's current value when its
  node runs) or **eager** (pushed on write, taking effect when the inlet's node runs). The
  user chooses; a mode is **locked**, derived and never read from a saved graph, when the
  outlet is promoted (lazy), the inlet is a drain inlet (eager), or the wire type allows only
  one. An edge locked both ways fails validation. A callback edge has no propagation.
- **An edge's write defers `on_change`.** It stores the linked value and marks the port
  dirty; before the node validates and its worker runs, the node resolves its dirty ports
  (the lazy pulls, then one `on_change` per port), however many edges wrote. A data node
  that does not run does not resolve them. A write the node makes itself, or a widget's or
  setting's write, fires `on_change` at once.
- `on_change` reports what a node receives, on inlets, swinglets and configs; an outlet's
  own write never fires it, and `as_outlet(..., on_change=…)` raises.
- **An immediate inlet** (a callback wire) takes effect on write, through two guards: the
  **echo guard** fires `on_change` only when the value differs before and after the store;
  the **re-entrancy guard** drops, without storing, a write that reaches an inlet whose
  `on_change` is running on this thread, closing a loop of immediate edges, and logs a
  warning. The reveal on unlink goes through the same guards.

*Absence.*

- A wire type that `holds_absence` (only `CallbackWire` in core) gives its types' fields
  room for `None`: an unsubscribed callback port reads `None`, saves JSON `null`, and a
  pool of callback elements drops absent entries. Every present value, an empty name
  included, is a subscription. A field that cannot hold absence refuses `null` on load.

**Considered.**

- *A closed `FlowType` enum stored on types, ports and edges*: a library could not add a
  kind of edge, three checks drifted apart, and the stored value made a config port reload
  as data.
- *Delete a displaced edge*: loses wiring the user may want back.
- *A link flag resolved once and saved*: its derived value came back as if declared, and a
  container's later write skipped the limits.
- *Freeze the last delivered value on unlink*: the user's value is lost, and callbacks need
  an unlink rule of their own. *Widgets write the linked value*: the edit is lost at the next
  delivery.
- *One `is_lazy` flag, overridden behind the user's back*: a promoted outlet silently undid
  the user's choice.
- *`on_change` at every edge write*: a node with several inputs would hear each one, in
  write order, before any of its inputs is complete.
- *Detect immediate loops at link time*: the loop can pass through Subgraph boundaries and
  relaying nodes; cutting at run time covers every shape.
- *An in-band "no subscription" default*: a real subscription equal to the default vanished.
- *Paired inlet and outlet ports drawn as one pin* for a swinglet: the doubling stays in the
  model and in saved files.

**Consequences.**

- A non-builtin wire type is an island: adapters do not bridge two wire types.
- A graph can hold edges that carry nothing (displaced or failing); they stay visible until
  the user removes them.
- Removing a data edge changes the node's input to its own value at its next run.
- A data node re-reads its own write only when it runs again; a node that must react only
  to input uses `on_change`.
- In a loop of immediate edges, the dropped inlet and its upstream outlet disagree until the
  next write.
