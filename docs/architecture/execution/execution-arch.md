---
status: current
doc_template: system-reference
scope: How a graph runs — assembly into one flow per EVENT node, execution groups and their runner threads, the VM's frame, the dirty-driven data nodes, and where each part has its own page
see-also:
  - assembly/assembly-arch.md
  - edges/edges-arch.md
  - callbacks/callbacks-arch.md
  - failures/exceptions-arch.md
  - ../../adr/0064-flows-that-share-a-node-share-a-runner.md
---

# Execution — Architecture

A graph is a passive structure: nothing in it runs until it is assembled and started.
Execution turns it into **flows**, one per EVENT node, and runs them in **frames**, one per
trigger. It follows the dual-flow model: control edges decide which node runs next, and
data edges carry the values a control node needs, evaluated just before it runs. A data
node is never walked on its own; it runs when a control node needs its value, and only when
something it depends on changed.

## Parts

| Part | Responsibility |
|---|---|
| **Assembly** | Checks the graph and builds one flow per EVENT node, without running a worker. [Assembly](assembly/assembly-arch.md) |
| **Flow** | One EVENT node's reach: its entry, its control-flow map, a **localized data flow** per control node (the data nodes that feed it, in dependency order), and its trigger queue. |
| **Trigger queue** | Holds a flow's pending triggers by its [`QueueMode`](../../reference/api/QueueMode.md), set on the EVENT node's subscription ([ADR 0010](../../adr/0010-event-source-queue-mode.md)). |
| **Execution group** | The flows that share a control node, run by one runner thread, one frame at a time, in trigger arrival order ([ADR 0064](../../adr/0064-flows-that-share-a-node-share-a-runner.md)). |
| **VM** | Runs one frame: walks the control nodes from the entry, evaluates each one's localized data flow before it, keeps a loopback stack for loops, and reports a worker's exception. One per graph run, shared by its runners, keeping no state between frames. |
| **Interpreter** | One per running graph: assembles it, registers each flow with its event subscription and queue, forms the execution groups, starts and stops them, and owns the callback dispatch. |
| **Edges** | Carry values from outlet to inlet, eager or lazy, through adapter chains. [Edges](edges/edges-arch.md) |
| **Callbacks** | Let a running node trigger the flows that listen for a name. [Callbacks](callbacks/callbacks-arch.md) |
| **[`ExecutionContext`](../../reference/api/ExecutionContext.md)** | What a worker receives: the trigger, the frame number, app-wide state, `emit_callback`, the frame's failures and the cancel flag. |

The node's side of all this is its lifecycle hooks:
[`on_assembly`](../../reference/api/BaseNode.md#on_assembly),
[`on_startup`](../../reference/api/BaseNode.md#on_startup),
[`on_frame_start`](../../reference/api/BaseNode.md#on_frame_start),
[`worker`](../../reference/api/BaseNode.md#worker),
[`on_frame_end`](../../reference/api/BaseNode.md#on_frame_end) and
[`on_shutdown`](../../reference/api/BaseNode.md#on_shutdown); the
[node canon](../../components/nodes/node-canon.md) shows them in use.

## A run

A run starts when the graph is compiled (assembled, nothing started) and then started: each
execution group's runner retains its nodes, the first retain of a node calling its
`on_startup`, and [`SystemEvent`](../../reference/api/SystemEvent.md)
[`BEGIN_PLAY`](../../reference/api/SystemEventType.md#begin_play) is dispatched. From then
on every trigger an EVENT node's source accepts becomes one frame of its flow. A stop
dispatches `SHUTDOWN`, gives the flows rooted at a Shutdown event node a grace period to
run, then stops every group after its running frame and discards the triggers still
queued; the last release of a node calls its `on_shutdown`.

**Data nodes are dirty-driven.** A data node runs its worker the first time it is evaluated
and afterwards only while one of its ports is dirty, so an unchanged one is skipped and
keeps its outlets ([ADR 0070](../../adr/0070-a-data-node-runs-at-least-once-per-instance.md)).
A lazy edge only marks its inlet dirty and the value is pulled when the node runs; an eager
edge pushes it at once. Either way the inlet's `on_change` runs once, just before the node
validates and its worker runs
([edges](edges/edges-arch.md)). A settings write dirties no port; which writes do, and how
a node that reads a setting runs again: the
[node canon](../../components/nodes/node-canon.md#rules).

## Invariants

- Each EVENT node roots exactly one flow. Several EVENT nodes on one event each root their
  own, and one dispatch triggers them all.
- A pure data cycle is refused at assembly; a cycle through a control node is a loop and
  is allowed.
- Flows that share a control node never run frames at the same time. Data edges never join
  groups: a value written in one group reaches another as it is written, not at a frame
  boundary.
- A data node that several groups evaluate runs under its node's lock; the first group to
  reach it in a frame computes it and the others read that result.
- A structural change waits for the frame barrier, the moment between two frames when
  none of a group's nodes is executing. A change that needs reassembly leaves the groups
  parked and stops the run, which starts again only under the graph's `autorestart`
  ([graph](../graph/graph-arch.md#running-a-graph)). There is no partial reassembly.
- A run is app-wide: every session sees the same run, and a worker's context carries no
  session ([ADR 0104](../../adr/0104-a-run-is-app-wide.md),
  [session and state](../session-and-state/session-and-state-arch.md)).
- A loop that keeps iterating past the VM's stack limit ends the frame with an error, as
  an infinite loop.
- A worker that raises is reported, retried at its next evaluation, and bails the branch,
  frame or run by the graph's policy ([worker exceptions](failures/exceptions-arch.md)).

## Decisions

[ADR 0010](../../adr/0010-event-source-queue-mode.md) queue mode,
[ADR 0036](../../adr/0036-groups-execute-through-their-boundary-nodes.md) Subgraphs run
through their boundary nodes,
[ADR 0064](../../adr/0064-flows-that-share-a-node-share-a-runner.md) execution groups,
[ADR 0066](../../adr/0066-a-worker-exception-bails-by-run-policy.md) bail policy,
[ADR 0070](../../adr/0070-a-data-node-runs-at-least-once-per-instance.md) first run,
[ADR 0097](../../adr/0097-pooled-callback-delivery.md) pooled delivery,
[ADR 0104](../../adr/0104-a-run-is-app-wide.md) a run is app-wide,
[ADR 0105](../../adr/0105-how-an-edge-carries-a-value-to-a-port.md) edges, propagation and the deferred `on_change`.
