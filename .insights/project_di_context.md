---
name: DI context uses module-level globals, not ContextVar
description: The DI context state lives in module-level globals on purpose — ContextVar broke hot-reload. Don't switch it back without understanding why.
type: project
---

The rule: [CS-S4](../docs/reference/coding-standards.md#cs-s4-never-contextvar-for-app-state).

The trap behind it: with a `ContextVar` for the DI state, a barn module that `BaseRegistry`
reloads captures a different `ContextVar` instance from the one the rest of the app reads.
Lookups miss and code gets the wrong injector, with no crash. The module-level globals in
`haywire/core/di/context.py` survive a reload because the registry reloads only barn
modules, never that one. Per-task isolation, if it is ever needed, goes on top of the
globals (push and pop), not in their place.
