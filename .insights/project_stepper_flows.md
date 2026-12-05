---
name: Multi-step flows use the shared stepper, and only the last step may write
description: haywire.ui.components.stepper requires the underlying operation be split into read-only phases plus one terminal mutating phase before a stepper UI can be built over it. Click handlers must RETURN the coroutine, never schedule it.
type: project
---

# Multi-step flows use the shared stepper, and only the last step may write

The rules: [stepper-arch.md](../docs/architecture/design/stepper-arch.md), *Why steps*
(plan before apply: split the operation into read-only phases and one terminal mutating
phase in the pipeline first, then build the panels) and *Rules that are load-bearing*
(return the coroutine from a click handler, never schedule it:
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
