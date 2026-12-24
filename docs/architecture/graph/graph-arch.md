---
status: current
doc_template: system-reference
scope: The graph as a document — nodes, edges, Variables and settings, the validation pipeline, Subgraphs (Groups and Macros) with their one id space, saving and loading, and how the studio compiles and runs a graph
see-also:
  - ../execution/execution-arch.md
  - ../execution/edges/edges-arch.md
  - ../../reference/glossary.md
  - ../../adr/0036-groups-execute-through-their-boundary-nodes.md
---

# Graph — Architecture

A **graph** is the document a user edits and runs, saved as a `.haywire` file: nodes, the
edges between their ports, Variables, the graph's own settings, and the **Subgraphs** its
Graph-nodes stand for. It is passive. Every change marks the nodes and edges it touched
dirty, and the graph's **validation pipeline** rebuilds them in debounced batches and
tells its subscribers (the canvas, panels, the studio's list of open graphs) what changed.
Running a graph means assembling it into flows ([execution](../execution/execution-arch.md)).

## Parts

| Part | Responsibility |
|---|---|
| [`BaseGraph`](../../reference/api/BaseGraph.md) | Holds the node and edge wrappers, Variables, its `props` and `meta` settings, and the table of Subgraph definitions; mints node ids; saves and loads. |
| [`NodeWrapper`](../../reference/api/NodeWrapper.md) | One live node: builds it from its registry class and rebuilds it on reload. A node whose class is missing or broken becomes a stand-in that keeps its data ([ADR 0058](../../adr/0058-a-broken-node-keeps-its-data.md)). |
| Edge wrapper | One live edge and its link lifecycle ([edges](../execution/edges/edges-arch.md)). |
| Validation pipeline | Collects dirty marks with their reasons, runs them in one batch, and notifies [subscribers](../../reference/api/BaseGraph.md#subscribe_to_validation). A batch runs once the marks pause for the debounce (50 ms), and at the latest five debounce periods (250 ms) after the first mark of its window, so marks that never pause still validate; each graph keeps its own window. A batch that changes structure first parks a running graph at its frame barrier. |
| Edit route | Applies every user edit to the graph as an undoable step ([ADR 0055](../../adr/0055-every-user-edit-takes-the-edit-route.md)). |
| Subgraph definition | The contents of one Graph-node: a graph of its own, stored in its host's Subgraph table. |
| Graph-node | The card standing for a Subgraph: a **Group** (interior saved in the host file) or a **Macro** placement (interior built from a library's `.hwm` template, [ADR 0037](../../adr/0037-macros-are-node-kind-components.md)). |

## Subgraphs

The two **boundary nodes** inside a Subgraph, Subgraph Input and Subgraph Output, define its
interface, and the card mirrors their ports as its own pins. The definition owns the
interface's shape; the card owns the port values. Values cross the boundary when the
boundary nodes execute; a callback subscription, which cannot wait for execution, is
relayed across at wiring time ([ADR 0041](../../adr/0041-callbacks-cross-a-subgraph-boundary.md)).
A collapse turns a convex selection into a Group and an expand lifts it back out, each an
undoable step. The [glossary](../../reference/glossary.md#encapsulation) has the
vocabulary.

## Running a graph

In the studio each open graph is an entry of the haystack, which compiles and runs it. A
**compile** assembles the graph and starts nothing; a **start** runs a compiled graph; the
play button does both. A failed compile reports why and leaves the graph stopped. Each
entry carries a run policy, saved with the haystack: `autorestart` (start the graph again
after a structural change stopped it, when it still compiles) and `on_exception_bail` (how
far a run gives up when a worker raises, [worker exceptions](../execution/failures/exceptions-arch.md)).

## Invariants

- Node ids are unique across a graph and every Subgraph beneath it, at any depth, so a node
  is found by id alone and a collapse or expand never remaps one.
- A validation batch that changes what a save records marks the graph unsaved; a batch of
  repaints alone does not. A save runs the graph's queued batch before it writes, so an edit
  made just before the save leaves the saved graph clean. On a running graph a structural
  batch first waits for the frames in progress, at most 2 s, whether a save or its debounce
  runs it.
- A Subgraph definition holds its nodes live: the objects the canvas draws are the ones the
  VM executes, inside a closed Group too.
- A Subgraph is a graph, with its own settings, Variables and validation; an inner node's
  graph settings tier is its Subgraph's ([ADR 0022](../../adr/0022-graph-settings-tier.md)).
- A graph and its Subgraphs validate under one lock, so the two graphs a card spans never
  validate at once.
- A Graph-node is a CONTROL node when control flow crosses its interface, otherwise a DATA
  node.
- A Macro placement's interior is runtime state: the host file saves the card and its port
  values, and the interior is rebuilt from the template on load
  ([ADR 0038](../../adr/0038-a-placements-interior-is-runtime-state.md)). A pasted placement
  gets an interior of its own.
- A macro file that breaks containment, or would contain itself, is refused when it
  registers ([`MacroRegistry`](../../reference/api/MacroRegistry.md)).
- A graph file stores what differs from the code
  ([ADR 0076](../../adr/0076-a-graph-file-stores-what-differs-from-the-code.md)); a changed
  declaration resets the node, and otherwise a node follows its changed code
  ([ADR 0077](../../adr/0077-a-changed-declaration-resets-the-node.md),
  [ADR 0078](../../adr/0078-a-node-follows-its-changed-code-where-nothing-conflicts.md)).

## Links

Decisions: [0022](../../adr/0022-graph-settings-tier.md),
[0036](../../adr/0036-groups-execute-through-their-boundary-nodes.md),
[0037](../../adr/0037-macros-are-node-kind-components.md),
[0038](../../adr/0038-a-placements-interior-is-runtime-state.md),
[0041](../../adr/0041-callbacks-cross-a-subgraph-boundary.md),
[0055](../../adr/0055-every-user-edit-takes-the-edit-route.md),
[0058](../../adr/0058-a-broken-node-keeps-its-data.md),
[0066](../../adr/0066-a-worker-exception-bails-by-run-policy.md),
[0076](../../adr/0076-a-graph-file-stores-what-differs-from-the-code.md).
API: [`BaseGraph`](../../reference/api/BaseGraph.md),
[`NodeWrapper`](../../reference/api/NodeWrapper.md),
[`MacroRegistry`](../../reference/api/MacroRegistry.md),
[`GraphDataMutated`](../../reference/api/GraphDataMutated.md).
