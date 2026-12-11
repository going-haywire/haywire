---
name: an-appstate-enables-after-its-batch-and-a-reload-starts-it-afresh
description: an AppState is created when its library registers it, but its on_enable runs only once every library enabled in the same batch has registered its components, so it may read any library; a hot reload of a state class disables the old instance and enables a new one, and what the old one held is lost, with no migration hook
status: accepted
see-also: ADR-0062, ADR-0077
---

# An AppState enables after its batch, and a reload starts it afresh

**Context.**

- An AppState's `on_enable` opens connections, loads models and reads other libraries' types,
  nodes and settings. At startup, libraries enable one after another, so a state enabled with
  its own library could not see a library enabled after it.
- Recorded on 2026-12-10 from the code (#390). The two phases came in with the load-order fix
  of 2026-05-27 (`47c8630c7`); the concept page is
  [session and state](../architecture/session-and-state/session-and-state-arch.md#invariants).

**Decision.**

- **Two phases.** A state class is instantiated when its library registers it (the
  registry's `CLASS_ADDED`), so it is reachable from then on. Its `on_enable` runs only after
  the whole enable batch: at startup, after every library has registered its components; for
  a library installed later, once that library has enabled.
- **No order inside a library.** One library's AppStates enable in a loop over its classes;
  one cannot count on another's `on_enable` having run. States that depend on each other
  belong in separate libraries.
- **A reload starts afresh.** A hot reload of a state class calls `on_disable` on the old
  instance, creates a new one from the new class and calls its `on_enable` at once. What the
  old instance held is lost; there is no hook to carry it over. Code looks a state up where it
  uses it, since a reference kept across a reload goes stale.

**Considered.**

- *`on_enable` as each library enables*: the order of libraries becomes the order a state
  may read in, and a state that reads a later library sees nothing. That was the bug the
  two phases fixed.
- *A dependency order between states*: declared dependencies, sorted. More machinery than one
  rule (separate libraries) for a case that is rare.
- *A migration hook on reload* (the new instance is handed the old one): a state holds
  connections, devices and threads whose meaning a code change may alter; carrying them over
  is the one case most likely to be wrong after an edit. Data a state must keep belongs in
  settings or a file. Nodes chose differently ([ADR 0062](0062-a-reload-keeps-the-previous-setup.md)):
  a node's setup is the user's work; a state's contents are not.

**Consequences.**

- A harness that sets the workspace root after the library boot runs `on_enable` before the
  root exists (`.insights/project_harness_states_not_enabled.md`).
- A reload of a state that holds a device closes and reopens it.
- Until [#461](https://github.com/going-haywire/haywire/issues/461) is fixed, a reloaded
  state is not marked enabled, so a later enable of its library would call its `on_enable` a
  second time; no path does that today.
