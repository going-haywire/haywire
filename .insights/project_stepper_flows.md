---
name: Multi-step flows use the shared stepper, and each writing step follows a read-only one
description: haywire.ui.components.stepper requires the underlying operation be split into read-only phases and a writing phase before a stepper UI can be built over it; a second writing step only after a step the user can end at (Add Source). Click handlers return the coroutine, never schedule it.
type: project
---

# Multi-step flows use the shared stepper, and each writing step follows a read-only one

The rules: [stepper-arch.md](../docs/architecture/design/stepper-arch.md), *Invariants*
(plan before apply: split the operation into read-only phases and a writing phase in the
pipeline first, then build the panels; one writing step, or a second only after a step the
user can end at, as Add Source subscribes and then offers *Refresh now*; return the
coroutine from a click handler, never schedule it:
[feedback_nicegui_async.md](feedback_nicegui_async.md)).

Traps the page does not carry:

- `marketstall.refresh()` still composes `fetch_sources()` / `resolve()` / `apply()` for
  the Farmhand tool and the first-enable auto-refresh; the phased path is the UI's. Don't
  delete it.
- `Popup` has no `"close"` event; the API is `popup.on_close(cb)`. `show_step_flow` wires
  `on_done` through it, so a terminal panel's Done button must only dismiss: passing
  `on_done` to the panel as well fires it twice.
- Type panels as `Panel[YourFlow]` (the alias is generic in the flow type), or every entry
  in the panel dict needs a `type: ignore`.
