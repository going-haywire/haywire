---
status: current
doc_template: system-reference
scope: How a running node starts other flows — listeners and emitters, what a callback edge carries, subscribing by edge or by name, Every and Pooled delivery with the emitter's backlog, and when an emit waits
see-also:
  - ../execution-arch.md
  - ../edges/edges-arch.md
  - ../../../guides/node-roles.md
  - ../../../adr/0097-pooled-callback-delivery.md
  - ../../../reference/glossary.md
---

# Callbacks — Architecture

A **callback** lets a running node start other flows. The node **emits** a name with a
payload, and every flow whose EVENT node **listens** for that name runs a frame for it, on
its own execution group, while the emitter goes on. Routing is by name, never through the
graph: a callback edge carries only the listener's **subscription** to the emitter, so the
emitter knows which names to emit.

## Parts

| Part | Responsibility |
|---|---|
| Listener | An EVENT node whose subscription is a [`CallbackEvent`](../../../reference/api/CallbackEvent.md). It roots its flow and publishes its subscription on a callback outlet. |
| Emitter | A node that calls [`emit_callback`](../../../reference/api/ExecutionContext.md#emit_callback), from its worker or a thread of its own, to the names in its pooled callback inlet. |
| Callback edge | On [`CallbackWire`](../../../reference/api/CallbackWire.md): carries the subscription value (an event name, or a library type's richer value) from a listener's outlet into the emitter's pool. |
| Callback manager | One per running graph: hands each emit to the flows registered for its names, each by its [`Delivery`](../../../reference/api/Delivery.md). |
| Pool and backlog | The pooled listeners of one emit share its callbacks; the emitter's [`BacklogSettings`](../../../reference/api/BacklogSettings.md) hold the ones waiting. |

A listener subscribes **by edge** (drawn from its callback outlet to the emitter) or **by
name**, where a node offers a name field and the two meet through the manager's routing
with no edge. Both work in one graph. The [node roles guide](../../../guides/node-roles.md)
shows emitters and listeners in use.

## Delivery: every or pooled

Each listener chooses, with its [`DeliverySettings`](../../../reference/api/DeliverySettings.md),
how it takes callbacks ([ADR 0097](../../../adr/0097-pooled-callback-delivery.md)).
**Every**, the default, runs its flow for every callback. **Pooled** shares the callbacks
with the other pooled listeners of the same emit: those form a **pool**, the next free
member runs each callback, and while every member is busy the callback waits in the
emitter's **backlog**, whose size and [behaviour when full](../../../reference/api/BacklogFull.md)
the emitter sets.

## Invariants

- Callbacks stay inside one running graph: they never cross to another graph or process.
- Listening flows are registered from the EVENT nodes' subscriptions, never from edges;
  assembly does not read callback edges.
- A subscription takes effect when it is written, with no node running. It passes through
  reroutes and Subgraph boundaries at once, and removing any edge on its path unsubscribes
  ([ADR 0041](../../../adr/0041-callbacks-cross-a-subgraph-boundary.md),
  [ADR 0046](../../../adr/0046-callback-absence-and-immediate-guards.md)).
- A callback port can be absent, meaning no subscription; a pool drops an absent entry.
- An emit never waits for a listener to run. It may wait up to 5 s for room, in a listener's
  full `BLOCK` queue or a full `Wait` backlog, but never on the runner thread of the group
  it would wait for: there the callback is dropped at once. So a node triggered from the UI
  emits from a thread of its own, never from the UI event loop.
- A dropped callback counts on the queue of the flow it was meant for, so the flow meter
  shows it.
- An emitter passes all its subscriber names in one emit. Emitting one name at a time still
  delivers, but makes each pooled listener a pool of its own.
- A pool is one emitter and its pooled listeners. A pooled flow is busy from the moment it
  is handed a callback until that frame ends, raised or not; its own queue holds only that
  callback, so its queue mode has no effect.
- Callbacks lose their order across a pool's members. Pooled flows that share a control node
  are one execution group and still run one after the other.
- A stop or a recompile drops every pool and backlog.

## Decisions

[ADR 0041](../../../adr/0041-callbacks-cross-a-subgraph-boundary.md) the Subgraph relay,
[ADR 0046](../../../adr/0046-callback-absence-and-immediate-guards.md) absence and the
immediate guards,
[ADR 0064](../../../adr/0064-flows-that-share-a-node-share-a-runner.md) execution groups,
[ADR 0097](../../../adr/0097-pooled-callback-delivery.md) pooled delivery.
API: [`CallbackEvent`](../../../reference/api/CallbackEvent.md),
[`ExecutionContext.emit_callback`](../../../reference/api/ExecutionContext.md#emit_callback),
[`Delivery`](../../../reference/api/Delivery.md),
[`DeliverySettings`](../../../reference/api/DeliverySettings.md),
[`BacklogSettings`](../../../reference/api/BacklogSettings.md),
[`BacklogFull`](../../../reference/api/BacklogFull.md),
[`QueueMode`](../../../reference/api/QueueMode.md).
