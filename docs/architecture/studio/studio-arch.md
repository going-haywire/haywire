---
status: current
doc_template: system-reference
scope: The studio as one running app — what the server serves, sessions and the other signal peers, the signal fabric, the shell, editors, panels and the canvas, the rules that hold across them, and which page covers each part
see-also:
  - app-shell/app-shell-arch.md
  - canvas/canvas-arch.md
  - rendering/rendering-arch.md
  - ../session-and-state/session-and-state-arch.md
  - ../../components/editors/editor-canon.md
  - ../../components/panels/panel-canon.md
  - ../../guides/signals.md
---

# Studio — Architecture

The **studio** is the running Haywire application: one server per project folder that
serves the workbench to every browser tab, runs the open graphs and hosts the Farmhand
server for agents. Its layout follows the workspaces of Blender and VS Code: named slots
around the page, each holding editors, and every editor and panel supplied by a library.
The studio itself owns little: which editor sits in which slot, when each one draws, and
how a change in one place reaches the others. Graph data, library state, settings and
execution belong to their own parts ([overview](../overview/overview-arch.md)). How it
looks to a person: the [studio tour](../../use/studio-tour.md).

## Parts

| Part | Responsibility |
|---|---|
| Studio app | The `haywire-studio` package. Builds the shared services once and serves one ASGI app: the page, NiceGUI's websocket, the code-intelligence endpoints and, when enabled, the Farmhand server at `/mcp`, all behind the network and authentication gates the security document sets. Creates a session for each page and tears it down when the page is gone. |
| Session | One browser tab: a signal peer with its own [`SessionContext`](../../reference/api/SessionContext.md), its own instance of every [`SessionState`](../../reference/api/SessionState.md) and its own shell. The session manager creates and removes sessions; it has no part in signal delivery. |
| Signal fabric | Every peer has a private bus that delivers a [`Signal`](../../reference/api/Signal.md) to the handlers subscribed to its class. A dispatcher fans a signal whose class is cross-session out to every peer. The peers are the sessions and the Farmhand host. |
| [`SessionContext`](../../reference/api/SessionContext.md) | What every editor and panel receives: the session's focus fields (active file, library, component, theme, key target, level mode), its principal and access checks, and the proxies into library state ([session and state](../session-and-state/session-and-state-arch.md)). |
| App shell | Lays out the five slots and the bars, routes reveal, close and keyboard commands, and keeps the page's access gate: [app shell](app-shell/app-shell-arch.md). |
| Editors | Fill the slots: [`BaseEditor`](../../reference/api/BaseEditor.md) subclasses declared with [`@editor`](../../reference/api/editor.md) and found by the [`EditorRegistry`](../../reference/api/EditorRegistry.md); each open tab is an [`EditorWrapper`](../../reference/api/EditorWrapper.md) ([editor canon](../../components/editors/editor-canon.md)). |
| Panels | Fill the [`Surface`](../../reference/api/Surface.md)s that editors host: [`BasePanel`](../../reference/api/BasePanel.md) subclasses declared with [`@panel`](../../reference/api/panel.md) and found by the [`PanelRegistry`](../../reference/api/PanelRegistry.md) ([panel canon](../../components/panels/panel-canon.md)). |
| Graph canvas | The surface the graph editor draws a graph on: a browser component driven from Python ([canvas](canvas/canvas-arch.md)). |
| Rendering | How state becomes the page: an editor's draw, its redraws, and the NiceGUI rules they keep ([rendering](rendering/rendering-arch.md)). |
| Multi-step flows | The popup for an operation worth breaking into steps ([multi-step flows](../design/stepper-arch.md)). |

## Invariants

- Core ships no editor. Every editor and panel, the studio's own included, comes from a
  library through the same registration as any other component, and core never imports a
  library: it reaches a library's editor only through a signal the editor's class claims
  ([`@reveal_on`](../../reference/api/reveal_on.md)).
- Sessions are isolated. Each tab has its own focus, selection, open editors and session
  state; a signal on one session's bus reaches no other unless its class is cross-session.
- Editors, panels and the shell never call each other: a change travels as a signal. An
  observation ([`Signal`](../../reference/api/Signal.md)) says what happened; an imperative
  ([`CommandSignal`](../../reference/api/CommandSignal.md)) asks for a change to the layout.
  A signal carries only what a subscriber cannot read from state (a delta, a reason, a
  transient input); for a fact about state it carries nothing, and the subscriber reads it
  from its owner (session state, app state, the graph). The [signals guide](../../guides/signals.md) has the
  authoring side.
- A bus matches by exact class: a handler subscribed to a class does not receive its
  subclasses ([ADR 0108](../../adr/0108-each-peer-has-a-typed-bus-and-a-class-flag-crosses-sessions.md)). A library that subscribes to another library's signal class lists that
  library as a dependency, so a hot reload reloads both and the class still matches.
- A handler that raises does not stop the others, and is recorded in the error ledger
  ([ADR 0061](../../adr/0061-errors-reach-the-ledger-at-named-boundaries.md)): one
  subscribed on the bus directly, and an editor's
  [`@redraw_on`](../../reference/api/redraw_on.md) or
  [`@react_on`](../../reference/api/react_on.md) handler alike. The editor's error is also
  kept on the tab's [`EditorWrapper`](../../reference/api/EditorWrapper.md), and no redraw
  follows. So is a failure in an editor's draw, focus, blur or close request.
- All session work runs on the server's event loop. Neither the bus nor the dispatcher is
  thread-safe: code on another thread (a file watcher, a runner) hands the signal to the
  loop first.
- A graph runs app-wide: no run belongs to a session, and a run goes on with no page open.
- What a session shows follows its principal's tier, read live: an editor or panel above
  the tier is not drawn at all
  ([ADR 0027](../../adr/0027-studio-authentication.md),
  [ADR 0051](../../adr/0051-operate-tier-and-the-canvas-lock.md)).
- A page is torn down when NiceGUI deletes it (its tab closed or reloaded and not back
  within the reconnect timeout), never on a dropped websocket: the shell first, then the
  session, then its session state.
- The studio serves plain HTTP unless the security document names a certificate and a key;
  browser features that need a secure context (clipboard, camera) then work only on
  `localhost` ([ADR 0028](../../adr/0028-security-document.md)).

## Links

ADRs: [0004](../../adr/0004-semantic-slot-names.md) (slot names),
[0026](../../adr/0026-studio-network-exposure.md),
[0027](../../adr/0027-studio-authentication.md) and
[0028](../../adr/0028-security-document.md) (network, authentication, the security
document), [0029](../../adr/0029-surface-model.md) (surfaces),
[0050](../../adr/0050-keyboard-commands-are-editor-addressed-command-signals.md)
(keyboard commands), [0061](../../adr/0061-errors-reach-the-ledger-at-named-boundaries.md)
(errors), [0084](../../adr/0084-a-library-imports-the-framework-through-the-author-api.md)
(the author API), [0108](../../adr/0108-each-peer-has-a-typed-bus-and-a-class-flag-crosses-sessions.md)
(the signal fabric). API: [`SessionContext`](../../reference/api/SessionContext.md),
[`Signal`](../../reference/api/Signal.md),
[`CommandSignal`](../../reference/api/CommandSignal.md),
[`signal_field`](../../reference/api/signal_field.md),
[`redraw_on`](../../reference/api/redraw_on.md),
[`react_on`](../../reference/api/react_on.md),
[`reveal_on`](../../reference/api/reveal_on.md). Agents' side:
[Farmhand canon](../../components/farmhands/farmhand-canon.md).
