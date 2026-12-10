---
name: a-displaced-edge-is-kept-and-can-take-over
description: a new edge on a full port end displaces the active one instead of deleting it; each end keeps two tiers, the linked edges and all edges displaced ones included, and when the active edge is deleted or stops working the oldest displaced edge that still works takes over
status: accepted
see-also: ADR-0040, ADR-0044, ADR-0048
---

# A displaced edge is kept and can take over

**Context.**

- An inlet usually takes one edge (its link ceiling,
  [ADR 0044](0044-link-ceiling.md)). A user who drags a second edge into it means "use this
  one now", not always "forget the other".
- Edges are the user's wiring: the graph saves every edge, and an edge that cannot work stays
  in the graph, drawn invalid, rather than being dropped behind the user's back.
- Recorded on 2026-12-10 from the code (#390); the concept page is
  [edges](../architecture/execution/edges/edges-arch.md#invariants).

**Decision.**

- **A full end displaces, it does not delete.** A new edge on an end at its ceiling becomes
  the linked one; the edge it replaced leaves the linked tier, stays in the graph and is
  drawn invalid.
- **Two tiers per end.** Each end of a port holds a link set: the **linked** edges, which
  build pipes, and **all** edges that target that end, displaced ones included
  ([ADR 0048](0048-swinglets.md) gives every port two link sets, one per end).
- **Take-over.** When the linked edge at an end that takes one link is deleted or stops
  working, the oldest displaced edge that still works is linked in its place. When none can,
  the inlet shows its own value again ([ADR 0040](0040-unlinking-reveals-the-own-value.md)).
- **Asymmetric notice.** An edge displaced at an inlet tells its source outlet, which drops it
  from its pipes; an edge displaced at an outlet does not tell its inlet, and is left drawn
  invalid for the user to clean up.

**Considered.**

- *Delete the displaced edge*: the simpler model, and the one most editors use. It loses
  wiring the user may want back, and a temporary edge (a test signal into an inlet) would
  cost the real one.
- *Refuse the new edge on a full end*: forces a delete before every rewire.

**Consequences.**

- A graph can hold edges that carry nothing; they are visible, drawn invalid, until the user
  removes them.
- Deleting the active edge can change what feeds an inlet without the user touching the other
  edge, by design.
