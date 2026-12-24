---
status: current
doc_template: system-reference
scope: The graph canvas — what runs in the browser and what in Python, the event protocol between them, node cards and edges, the viewport, minimap and stage view, how a gesture becomes an edit, and why large graphs load in chunks
see-also:
  - ../studio-arch.md
  - ../rendering/rendering-arch.md
  - ../../graph/graph-arch.md
  - ../../../components/skins/skin-canon.md
---

# Canvas — Architecture

The **graph canvas** is where a graph is drawn and edited: node cards on a pannable,
zoomable plane, edges between their pins, a minimap in the corner. It is split on purpose
([ADR 0109](../../../adr/0109-the-browser-runs-the-gesture-python-decides.md)).
Everything a pointer does for every frame (drag, pan, zoom, box select, drawing a wire, the
edge paths) runs in the browser, in core's Vue components, so a gesture never waits for
the server. Everything that decides (the graph, what a gesture means, whether this session
may do it) stays in Python, in the graph editor library (`haybale-graph-editor`). The two
talk through one protocol of typed events.

## Parts

| Part | Where | Responsibility |
|---|---|---|
| Canvas component | core, browser | The plane: draws the edges as SVG, hosts the node cards, runs every pointer gesture, and reports what the user did as a user event. |
| Pan and zoom container | core, browser | Owns the viewport. Python holds only the last settled one, sent once per gesture. |
| Minimap | core, browser | Follows the viewport from the browser's own events, with no round trip to the server. |
| Event protocol | core | One Python dataclass per event type, in two families: *user* events (browser to Python: a drag ended, an edge was drawn, a menu was asked for) and *sync* events (Python to browser: add, move or remove a card, the edges, the selection). The browser's constants are generated from the Python classes. |
| Canvas manager | graph editor | One per canvas: builds the components, dispatches each user event to the handler that declares it, and turns graph changes into sync events. |
| Node cards | graph editor, core | A card is NiceGUI elements built by the node's skin, positioned by the node's props ([ADR 0053](../../../adr/0053-position-lives-in-props.md)); the patch view draws with the node's patch skin, the stage view with its stage skin ([ADR 0056](../../../adr/0056-the-view-picks-the-skin.md), [skin canon](../../../components/skins/skin-canon.md)). |
| Graph editor | graph editor | The editor that holds canvases: one tab per document, one level per open Group, each level with a patch canvas and, once first shown, a stage canvas, both kept alive while the level is open ([ADR 0054](../../../adr/0054-the-stage-view.md)). |

## Invariants

- The graph is the truth; the browser shows it. A gesture changes nothing until its user
  event reaches Python and the edit lands; the graph's validation then tells the canvas
  what to add, move or remove. A gesture that is refused changes nothing, and a refused
  drag or resize snaps back to the model.
- Every edit a canvas makes goes through the session's edit route for its level
  ([ADR 0055](../../../adr/0055-every-user-edit-takes-the-edit-route.md)).
- The size the browser measures on a card's auto axis is no edit: it is written to the
  node's props without the edit route, so it is no undo step and leaves the graph saved, and
  the next save writes it. A resize with the gadget is an edit like any other.
- Each handler declares the lowest level mode it runs in. The browser starts only the
  gestures the current mode allows, from the same table, and Python checks it again on
  arrival ([ADR 0060](../../../adr/0060-the-browser-projects-the-route.md),
  [ADR 0051](../../../adr/0051-operate-tier-and-the-canvas-lock.md)).
- Event types are defined once, in Python. The generated browser file is checked in, and
  a test fails when it no longer matches the Python classes.
- Python drives the canvas component only by sync events and properties, and the component
  reports only by user events. No frame waits on the websocket: viewport and minimap
  updates stay in the browser.
- Edges go out as one message per validation pass, never one per edge: each message costs
  the browser time per mounted node, so a message per edge made a load O(nodes × edges).
  What else large graphs cost, and what was tried:
  [ADR 0006](../../../adr/0006-node-render-performance.md).
- A large graph mounts in chunks behind a blocking overlay, so the server stays responsive
  and nobody touches a half-mounted canvas; closing the editor cancels the load.
- Every canvas on screen has its own id, and its parts find each other by it: two canvases
  (patch and stage, or two levels) never take each other's viewport.

## Links

ADRs: [0006](../../../adr/0006-node-render-performance.md) (render performance),
[0051](../../../adr/0051-operate-tier-and-the-canvas-lock.md) (the canvas lock),
[0053](../../../adr/0053-position-lives-in-props.md) (positions),
[0054](../../../adr/0054-the-stage-view.md) (stage view),
[0055](../../../adr/0055-every-user-edit-takes-the-edit-route.md) (the edit route),
[0056](../../../adr/0056-the-view-picks-the-skin.md) and
[0057](../../../adr/0057-the-default-skins-live-in-the-graph-editor.md) (skins),
[0060](../../../adr/0060-the-browser-projects-the-route.md) (the browser projects the
route), [0109](../../../adr/0109-the-browser-runs-the-gesture-python-decides.md) (the split). The graph it draws: [graph](../../graph/graph-arch.md). Design tokens of the canvas:
the [design guide](../../../reference/design-guide.md#27-canvas-node-tokens).
