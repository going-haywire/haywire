---
status: current
doc_template: system-reference
scope: Where a library's runtime data lives — AppState and SessionState, the registry that finds them and the container that holds them, the enable and session lifecycles, signal fields, what a hot reload does to state, and why workers see app state only
see-also:
  - ../../components/states/state-canon.md
  - ../../guides/signals.md
  - ../library-system/library-system-arch.md
  - ../hot-reload/hot-reload-arch.md
  - ../../reference/glossary.md
---

# Session and State — Architecture

A library keeps its runtime data (connections, caches, devices, loaded models) in
**states**. An [`AppState`](../../reference/api/AppState.md) exists once per studio and is
shared by every session and every running graph; a
[`SessionState`](../../reference/api/SessionState.md) exists once per **session**, one
browser connection. Code reaches a state by its class, through the context it is handed.
States are runtime only: configuration a user sets and keeps belongs in
[settings](../settings/settings-arch.md). How to write one is the
[state canon](../../components/states/state-canon.md).

## Parts

| Part | Responsibility |
|---|---|
| [`LibraryState`](../../reference/api/LibraryState.md) | The common base: the `on_enable` and `on_disable` hooks. Declared with [`@state`](../../reference/api/state.md). |
| [`StateRegistry`](../../reference/api/StateRegistry.md) | Finds a library's state classes when it scans its folders. Holds classes, never instances. |
| State container | Holds the instances, one per AppState class and one per SessionState class and session, and runs their hooks as libraries enable, sessions attach and detach, and classes reload ([`get_library_state_container`](../../reference/api/get_library_state_container.md)). |
| [`SessionContext`](../../reference/api/SessionContext.md) | What every editor and panel receives: [`app_data`](../../reference/api/SessionContext.md#app_data) and its session's [`data`](../../reference/api/SessionContext.md#data). |
| [`ExecutionContext`](../../reference/api/ExecutionContext.md) | What a worker receives: [`app_data`](../../reference/api/ExecutionContext.md#app_data) only. |
| [`signal_field`](../../reference/api/signal_field.md) | A state attribute that publishes a [`Signal`](../../reference/api/Signal.md) when written ([signals guide](../../guides/signals.md)). |

## Invariants

- An AppState is created as soon as its library registers it and is reachable from then on.
  Its `on_enable` runs only after every library enabled with it has registered its
  components, so it may read any installed library's types, nodes and settings. A library
  installed later goes through the same two steps
  ([ADR 0103](../../adr/0103-an-appstate-enables-after-its-batch-and-a-reload-starts-it-afresh.md)).
- Within one library, one AppState's `on_enable` cannot count on another's having run;
  states that depend on each other belong in separate libraries.
- A SessionState is created for every session, also for a session that attaches after its
  class registered, and learns its session id before `on_enable`, never in `__init__`. It
  is disabled and dropped when its session detaches.
- Stopping the studio disables every state: the sessions are removed first, which
  disables their SessionStates, then the AppStates, library by library in the reverse of
  the order the libraries were loaded in.
- A SessionState never holds a [`LibrarySettings`](../../reference/api/LibrarySettings.md):
  settings are app-wide. The class is refused when it is defined.
- A run is app-wide, so a worker sees app state only: an
  [`ExecutionContext`](../../reference/api/ExecutionContext.md) has no session data ([ADR 0104](../../adr/0104-a-run-is-app-wide.md)).
- A hot reload of a state class disables the old instance and enables a new one; what it
  held is lost, by design ([ADR 0103](../../adr/0103-an-appstate-enables-after-its-batch-and-a-reload-starts-it-afresh.md)). Code looks a state up where it uses it, since a reference kept
  across a reload goes stale. The reloaded class's signal fields are new signals; editors
  and panels pick them up when they rebuild.
- A signal field publishes when it is written with a different object: on its session's bus
  for a session field, to every session for an AppState field.
- A state is neither saved nor a channel between libraries: data it must keep goes to
  settings or a file, and one library uses another's state by importing its class.

## Links

ADRs: [0103](../../adr/0103-an-appstate-enables-after-its-batch-and-a-reload-starts-it-afresh.md) (enable and reload),
[0104](../../adr/0104-a-run-is-app-wide.md) (a run is app-wide). API: [`AppState`](../../reference/api/AppState.md),
[`SessionState`](../../reference/api/SessionState.md),
[`LibraryState`](../../reference/api/LibraryState.md),
[`StateRegistry`](../../reference/api/StateRegistry.md),
[`SessionContext`](../../reference/api/SessionContext.md),
[`signal_field`](../../reference/api/signal_field.md).
Wiring at startup: [library system](../library-system/library-system-arch.md); the reload
pipeline: [hot reload](../hot-reload/hot-reload-arch.md).
