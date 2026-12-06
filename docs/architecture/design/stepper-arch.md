---
status: current
doc_template: system-reference
scope: Multi-step flows on the stepper shell — when an operation deserves steps, the parts of a flow, and the rules that keep plan before apply, attribute every wait, keep failure local and let the user decide
see-also:
  - ../studio/studio-arch.md
  - ../studio/rendering/rendering-arch.md
---

# Multi-step flows

Some operations are worth breaking into steps: the ones that take seconds, reach the
network, or write something the user would want to see coming. The stepper is
the popup for them: a progress bar, one panel per
step, an error banner, and a button that moves on. The Share Project wizard set the
shape; Refresh Libraries, Install or Update, Uninstall Library, Add Source, New Node and
Promote to Macro follow it. Anything with the same profile uses it rather than a chain of
modals.

Two signs that a modal wants to be a flow. It states a *claim* the app could check: the
old uninstall dialog warned that graphs using the library would break without looking,
while the flow's impact step searches the workspace's graphs and reports what it finds. Or
it asks *after* acting: the old Add Source dialog subscribed first and asked about name
collisions second, so cancelling left a live subscription behind.

## Parts

| Part | Responsibility |
|---|---|
| Flow state | The flow's state machine: the step names and titles, one coroutine per step that advances from it, the current step, its error and the warnings so far. No NiceGUI in it, so tests drive a flow without a browser. |
| Panels | One function per step that draws its body and ends with the button that advances it. |
| Shell | Opens the popup and draws the progress bar, the error banner with *Retry*, the warnings and the current step's panel. |
| Advance helpers | Re-render after a step; the one for a slow step also holds its button in a loading state while it runs. |
| Copy | The step vocabulary and texts, kept apart from the logic. |

The contract of each part is in the docstrings of `haywire.ui.components.stepper`. A flow
lives in a folder of its own with these parts as files; the marketplace's refresh flow is
a complete one (`barn/haybale-marketplace/haybale_marketplace/editors/_refresh_flow/`).

## Invariants

- **Plan before apply.** Every step that writes follows one that only reads and reports
  what the write would do, so the user sees a change before it happens and leaving the
  flow early leaves nothing behind. This is a property of how the operation is cut, not of
  the shell: a flow that writes in its first step gains nothing from being a flow.
- **What the user approved is what runs.** When a reading step computes what the writing
  step needs (a resolver's dry run, a fetched catalog), it hands it on instead of the
  writing step computing it again: a recomputed plan can differ from the one on screen.
  The underlying call takes the plan as an optional argument, so callers outside the flow
  are unchanged.
- **One writing step**, by default. A second one is allowed only after a step the user can
  honestly end at: Add Source subscribes, then offers *Refresh now* and *Done*, because the
  subscription holds whether or not a refresh succeeds. If the user cannot stop in
  between, it is one operation and one step.
- **The wait is attributed.** Blocking work runs in a thread, with its own step's button
  loading, so the progress always names what is being waited on. On the event loop it
  would starve NiceGUI's heartbeat and the browser would drop the connection.
- **Failure is local.** A failed step stays where it is with its error and *Retry*.
  Nothing is rolled back, because nothing past the failure was written. A retry clears the
  error and keeps the warnings: a warning describes something that stays true (a stale
  lock file), and warnings gather down the flow.
- **Inform rather than block.** A step that finds a consequence shows it and lets the user
  decide, with the writing step's button as the gate (the graphs that use a library about
  to be uninstalled). A step blocks only when the operation is certain to break something
  and the app can say so without doubt (the share wizard's preconditions). A block the user
  cannot override is a dead end whenever the app's model is wrong.
- **A click handler returns the coroutine**, never schedules it, so the step runs with its
  page's context ([rendering](../studio/rendering/rendering-arch.md)).
- The popup can be closed at any step; closing it is how a user abandons a flow.

## Links

No ADR decides the stepper yet. The traps the page leaves out:
`.insights/project_stepper_flows.md`. Where the popup sits among the studio's parts:
[studio](../studio/studio-arch.md).
