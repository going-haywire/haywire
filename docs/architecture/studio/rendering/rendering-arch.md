---
status: current
doc_template: system-reference
scope: How the studio turns state into the page — NiceGUI's element tree, an editor's draw and what makes it draw again, keep-alive tabs, browser components for per-frame work, the event-loop rules every draw keeps, what an element costs, and the design system's element helpers
see-also:
  - ../studio-arch.md
  - ../app-shell/app-shell-arch.md
  - ../canvas/canvas-arch.md
  - ../../../reference/design-guide.md
  - ../../../guides/signals.md
---

# Rendering — Architecture

The studio's page is built with [NiceGUI](https://nicegui.io): the server holds a tree of
elements for each page and NiceGUI mirrors it into the browser over the page's websocket,
where Vue and Quasar draw it. An editor shows state by building elements into its area;
when that state changes, it builds them again. Work that must happen on every frame (a
drag, a pan, a minimap) is a Vue component of its own that runs in the browser and reports
back. This page is about that cycle: what draws, what triggers a draw, and the rules a
draw keeps. Where an editor sits is the [app shell](../app-shell/app-shell-arch.md)'s.

## Parts

| Part | Responsibility |
|---|---|
| Tab panels | Each slot keeps one panel per tab, all mounted (keep-alive); switching tabs shows another panel and redraws nothing. A tab's editor draws the first time its tab is shown. |
| Draw | [`BaseEditor.draw`](../../../reference/api/BaseEditor.md#draw) builds the editor into its panel, which the wrapper has emptied; a redraw empties the panel and calls it again. |
| Redraw triggers | An editor's [`@redraw_on`](../../../reference/api/redraw_on.md) handlers (the wrapper redraws after each one that runs); explicit redraws from [`@react_on`](../../../reference/api/react_on.md) handlers; for a panel host such as Properties, the `redraw_on=` its panels declare ([`@panel`](../../../reference/api/panel.md)). State that drives a draw is a [`signal_field`](../../../reference/api/signal_field.md), which publishes when written. |
| Browser components | Vue components for what runs per frame or per key press: the graph canvas, pan and zoom, the minimap, the number drag, popups, the key listener, the access gate. Python sets their properties and calls their methods; they report through events ([canvas](../canvas/canvas-arch.md)). |
| [`hui`](../../../reference/api/hui.md) | The design system's element helpers (headers, rows, buttons, menus, dialogs, icons). Editors and panels build with them, so the [design guide](../../../reference/design-guide.md)'s rules hold in one place. |

## Invariants

- A draw rebuilds from current state; it never patches what an earlier draw left. Handlers
  stay cheap and the work goes into the draw.
- An editor redraws once for each of its `@redraw_on` handlers that runs: two handlers on
  one signal are two redraws. A panel host redraws once per turn of the event loop, however
  many of its panels' signals arrive in that turn
  ([ADR 0029](../../../adr/0029-surface-model.md): a host redraws its tree as a unit).
- Tabs in the background stay current: their handlers run whether or not their tab is in
  front, so a tab coming forward is already drawn.
- A handler is called synchronously on the event loop; a handler written as a coroutine is
  never awaited.
- Every element is created and changed on the event loop, inside its page's context. Code
  on another thread (a file watcher, a runner) hands its work to the loop. A hot reload the
  file watcher reports on its thread reaches the UI on the loop: the editor registry, the
  skin factory and a panel host's redraw coordinator hand it over through `LoopScheduler`,
  and handle one reported on the loop (an install from the studio) at once. A redraw that a
  hot reload starts enters the page's client first. A click handler that awaits returns its
  coroutine for NiceGUI to schedule: a task scheduled by hand has no page context, and
  `ui.notify` or a new element then fails (the trap in full:
  `.insights/feedback_nicegui_async.md`).
- NiceGUI re-renders the whole page for every message from the server, with no
  memoization, and a Vue element costs about three times a plain tag. So parts repeated per
  pin or per port are plain HTML elements, a message per item is avoided, and a large graph
  costs per mounted element ([ADR 0006](../../../adr/0006-node-render-performance.md);
  measured: `.insights/project_browser_rendering_cost.md`).
- No colour, size or stacking order is written into a draw: each comes from a theme token
  through `hui` or a `--hw-*` variable ([design guide](../../../reference/design-guide.md)).
- A draw that raises is recorded in the error ledger and leaves what it built so far; the
  rest of the page keeps working. An editor that cannot be built shows a placeholder in its
  panel.

## Links

ADRs: [0006](../../../adr/0006-node-render-performance.md) (render performance),
[0029](../../../adr/0029-surface-model.md) (surfaces and their redraw). API:
[`BaseEditor`](../../../reference/api/BaseEditor.md),
[`redraw_on`](../../../reference/api/redraw_on.md),
[`react_on`](../../../reference/api/react_on.md),
[`signal_field`](../../../reference/api/signal_field.md),
[`panel`](../../../reference/api/panel.md), [`hui`](../../../reference/api/hui.md).
Writing an editor or a panel: the [editor canon](../../../components/editors/editor-canon.md)
and the [panel canon](../../../components/panels/panel-canon.md).
