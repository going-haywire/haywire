---
name: a-run-is-app-wide
description: a graph runs once for the studio, not per session; every session sees the same run, and a worker's ExecutionContext carries app_data only, never a session's state, since the run has no session that started it
status: accepted
see-also: ADR-0051, ADR-0063, ADR-0064, ADR-0103
---

# A run is app-wide

**Context.**

- A studio serves many sessions (browser connections) at once, and a graph keeps running with
  no browser open. Its triggers come from devices, timers and callbacks as often as from a
  click.
- A library keeps per-session data in a SessionState and app data in an AppState
  ([ADR 0103](0103-an-appstate-enables-after-its-batch-and-a-reload-starts-it-afresh.md)).
- Recorded on 2026-12-10 from the code (#390); the concept pages are
  [session and state](../architecture/session-and-state/session-and-state-arch.md#invariants)
  and [execution](../architecture/execution/execution-arch.md).

**Decision.**

- **One run per graph for the whole studio.** Every session sees the same run; none owns it.
- **A worker sees app state only.** Its [`ExecutionContext`](../reference/api/ExecutionContext.md)
  has `app_data` and no `data`: the VM has no notion of which session, if any, caused a
  trigger.
- What differs per session is the view of the run (selection, canvas lock, undo origin,
  [ADR 0051](0051-operate-tier-and-the-canvas-lock.md),
  [ADR 0063](0063-undo-steps-carry-their-origin.md)), never the run.

**Considered.**

- *A run per session*: each browser would run its own copy, and a device or port a graph
  opens would be opened once per viewer.
- *A context carrying the session that triggered*: most triggers have none, and a worker that
  read session data would behave differently by who happened to click.

**Consequences.**

- A node that must reach a user's session does it through app state or a signal, not its
  context.
- Running a graph per user would be a new decision that supersedes this one.
