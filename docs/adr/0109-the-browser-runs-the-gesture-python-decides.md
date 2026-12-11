---
name: the-browser-runs-the-gesture-python-decides
description: the graph canvas is split on purpose; everything a pointer does every frame (drag, pan, zoom, box select, drawing a wire, the viewport, the minimap) runs in the browser, everything that decides (the graph, what a gesture means, whether this session may do it) stays in Python; the two talk through one protocol of typed events defined once in Python and generated for the browser
status: accepted
see-also: ADR-0006, ADR-0053, ADR-0055, ADR-0060
---

# The browser runs the gesture, Python decides

**Context.**

- A NiceGUI page is driven from Python over a websocket. A drag or a pan that waited for the
  server on every frame would stutter with the network and the server's load.
- The graph, the edit route and access checks live in Python
  ([ADR 0055](0055-every-user-edit-takes-the-edit-route.md)); a second copy in the browser
  would drift ([ADR 0060](0060-the-browser-projects-the-route.md) removed one).
- Recorded on 2026-12-10 from the code (#408); the concept page is
  [the canvas](../architecture/studio/canvas/canvas-arch.md).

**Decision.**

- **The browser owns every frame.** Dragging, panning, zooming, box select, drawing a wire and
  the edge paths run in core's Vue components. The viewport and the minimap stay there;
  Python holds only the last settled viewport, sent once per gesture. No frame waits on the
  websocket.
- **Python owns every decision.** A gesture changes nothing until its user event reaches
  Python and the edit lands; the graph's validation then tells the canvas what to add, move
  or remove. A refused gesture snaps back to the model.
- **One protocol, defined in Python.** Each event type is one Python dataclass, in two
  families: *user* events (browser to Python, at the end of a gesture) and *sync* events
  (Python to browser). The browser's constants are generated from the Python classes, the
  generated file is checked in, and a test fails when it no longer matches.
- **Python drives the component only by sync events and properties, and the component
  reports only by user events.** Which gestures the browser starts is projected from the
  handler table ([ADR 0060](0060-the-browser-projects-the-route.md)).

**Considered.**

- *Everything in Python* (each card and edge a NiceGUI element moved from the server):
  simplest to reason about, but every frame of a gesture is a round trip.
- *A browser-side graph model*: smooth, but two truths, and access and validation would be
  decided where the user can change them.
- *Hand-written event names on both sides*: they drift; a renamed event fails silently.

**Consequences.**

- What a large graph costs in the browser, and what was tried, is
  [ADR 0006](0006-node-render-performance.md).
- Until [#462](https://github.com/going-haywire/haywire/issues/462) is fixed, the protocol
  holds a per-frame drag event (`userDragUpdate`) that Python handles and the browser never
  sends; wired up, it would break "no frame waits on the websocket".
