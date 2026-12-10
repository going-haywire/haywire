---
status: current
doc_template: system-reference
scope: How a graph becomes flows — the flat view over the Subgraph tree, node preparation, one flow per EVENT node, the control-flow map and the localized data flows, and what assembly refuses
see-also:
  - ../execution-arch.md
  - ../../graph/graph-arch.md
  - ../edges/edges-arch.md
  - ../../../adr/0036-groups-execute-through-their-boundary-nodes.md
---

# Assembly — Architecture

**Assembly** turns a graph into the flows the VM runs; the graph itself is never executed.
It runs when a graph is compiled, before anything starts, and builds one flow per EVENT
node: a map of where each control node's outlets lead, and for each control node the data
nodes it needs, in the order they must run. An invalid graph fails assembly as a whole,
with a message that says what is wrong.

## Parts

| Part | Responsibility |
|---|---|
| **Assembly manager** (`FlowAssemblyManager`) | The entry point: checks the graph, prepares every node, finds the EVENT nodes and builds a flow for each. |
| **Flat view** | Shows the host graph and every Subgraph beneath it as one graph, over the live node objects, and turns each Subgraph boundary into the crossings the builders follow ([ADR 0036](../../../adr/0036-groups-execute-through-their-boundary-nodes.md)). |
| **Node preparation** | Calls each node's [`on_assembly`](../../../reference/api/BaseNode.md#on_assembly) so it can cache what its worker needs from the graph's structure. |
| **Control-flow builder** | Maps each control outlet to the node it leads to and marks loop nodes: a map, not a sequence, since the outlet a worker returns picks the path at run time. |
| **Data-flow builder** | For each control node, walks back from its data inlets to the data nodes that feed them, refuses a pure data cycle, and orders them so every node runs after its inputs. |

## What assembly refuses

- A Subgraph whose contents break containment: it holds exactly one Subgraph Input and one
  Subgraph Output, and no EVENT or OUTPUT node.
- A Subgraph bound by two Graph-nodes, since a crossing could then return to either.
- A node whose `on_assembly` reports it not ready. Every node gets its turn first, so one
  failed assembly names them all, each against its own card.
- A cycle made of data edges only. A cycle through a control node is a loop and is fine.

## Invariants

- Assembly runs no worker and no `on_startup`; of a node's code, only `on_assembly`. A
  graph compiled and never started holds no resources.
- Each EVENT node roots exactly one flow. Several EVENT nodes on one event each root their own flow
  ([ADR 0064](../../../adr/0064-flows-that-share-a-node-share-a-runner.md)).
- A data node is part of a flow only through a control node's localized data flow; no
  global data order exists.
- Callback edges play no part. The flows that listen for a callback are found from each
  EVENT node's subscription ([callbacks](../callbacks/callbacks-arch.md)).
- Every assembly is whole. A structural change that needs reassembly leaves the run
  parked, never reassembled in part; the haystack then stops it, and starts it again only
  under the graph's `autorestart`, and that start assembles the graph again from scratch
  ([ADR 0064](../../../adr/0064-flows-that-share-a-node-share-a-runner.md), D8 and D14).
- Subgraph containment is checked only here, for the Subgraphs a host contains. A macro
  document open in its own tab is never assembled, so the macro registry checks each
  template when it loads it.
- Node ids are unique across the Subgraph tree, so the flat view finds a node by id with
  nothing to translate ([graph](../../graph/graph-arch.md#subgraphs)).
- The ordering walks read dependencies from the inlet side, the side where the flat view
  joins a data-only Subgraph's interior to the nodes it feeds.

## Links

- Decisions: [ADR 0036](../../../adr/0036-groups-execute-through-their-boundary-nodes.md),
  [ADR 0064](../../../adr/0064-flows-that-share-a-node-share-a-runner.md).
- Node side: [`BaseNode.on_assembly`](../../../reference/api/BaseNode.md#on_assembly),
  [`NodeType`](../../../reference/api/NodeType.md).
- Where the flows go next: [execution](../execution-arch.md).
