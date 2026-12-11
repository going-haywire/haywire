---
name: each-peer-has-a-typed-bus-and-a-class-flag-crosses-sessions
description: the studio's signal fabric is typed pub/sub, not broadcast-and-filter; each peer (a session, the Farmhand host) has a private bus that delivers a signal to the handlers subscribed to its exact class; a signal carries only what a subscriber cannot read from state; a class flag, cross_session, makes a dispatcher fan a signal out to every peer
status: accepted
see-also: ADR-0050, ADR-0061
---

# Each peer has a typed bus, and a class flag crosses sessions

**Context.**

- Editors, panels and the shell never call each other; a change travels as a signal.
- Until 2026-05-14 a session had one callback: the shell passed every signal to every editor,
  and each editor filtered with `isinstance`. An editor that hosts other libraries' panels
  (Properties) could not know what they needed, and kept a hardcoded list that missed them.
- On 2026-05-14 typed pub/sub replaced it (`a5f0abc1c`); its design, deleted from the tree
  since, is in git at `internals/speculatives/event_bus_redesign.md` (`a5f0abc1c`). On
  2026-08-21 fan-out moved out of the session manager into a dispatcher and its peers
  (`cc149812b`), and the Farmhand host became a peer (`3090c593d`).
- Recorded on 2026-12-10 from the code (#408); the concept page is
  [the studio](../architecture/studio/studio-arch.md#invariants), the authoring side the
  [signals guide](../guides/signals.md).

**Decision.**

- **Typed pub/sub.** A [`Signal`](../reference/api/Signal.md) is a class; a handler subscribes
  to a class, and a publish reaches only the handlers subscribed to `type(signal)`. No string
  topics, no enum, no third-party bus.
- **Exact class.** A handler subscribed to a class does not receive its subclasses. A grouping
  base class is subscribed to only when it is published itself.
- **One private bus per peer.** A peer is a session or the Farmhand host. A signal on one
  peer's bus reaches no other peer.
- **A class flag crosses sessions.** A class with `cross_session = True` is handed to a
  dispatcher, which delivers it to every peer, the publisher included. The flag belongs to
  the class, never to a publish call: a fact about app-wide state crosses, a fact about one
  session does not.
- **A signal carries only what a subscriber cannot read from state**: a delta, a reason, a
  transient input. A signal that states a fact about state carries nothing, and the
  subscriber reads the state from its owner.
- **A raising handler does not stop the others**
  ([ADR 0061](0061-errors-reach-the-ledger-at-named-boundaries.md)).

**Considered.**

- *Broadcast and filter* (the model before): every receiver sees every signal and must know
  every class it cares about in advance; a host editor cannot.
- *Subclass matching* (`isinstance`): a new subclass in one library would reach handlers in
  another that never asked for it, and the order of delivery would depend on the hierarchy.
- *One app-wide bus*: sessions would see each other's focus and selection; a session would
  filter by id, which is broadcast-and-filter again.
- *Signals that carry the new state*: a late or dropped signal would leave a subscriber
  holding a stale copy; reading the owner is always current.

**Consequences.**

- A library that subscribes to another library's signal class lists it as a dependency, so a
  hot reload reloads both and the class still matches.
- The Farmhand host receives cross-session signals like a session, so agents see the same
  app-wide facts.
