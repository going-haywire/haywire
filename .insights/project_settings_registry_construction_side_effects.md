---
name: Constructing a SettingsRegistry() mutates global settings state
description: SettingsRegistry.__init__ is not side-effect-free — it repoints FrameworkSettings._registry and drains the module-level _pending_global queue. A bare library or framework bag reads the ambient settings registry, so a library system or a test that moves the ambient moves every bag built after it.
type: project
---

# Constructing a `SettingsRegistry()` mutates global settings state

**TL;DR:** `SettingsRegistry.__init__` is *not* side-effect-free: it repoints the class-level
`FrameworkSettings._registry` at the new instance and drains the module-level
`_pending_global` queue into it. And a bare `SomeLibrarySettings()` or
`SomeFrameworkSettings()` reads the **ambient** settings registry
(`haywire.core.di.context`), so whatever moves the ambient (a second library system, a test)
moves every such bag built afterwards.

## Registration

1. `FrameworkSettings.__init_subclass__` ([settings_framework.py](../packages/haywire-core/src/haywire/core/settings/settings_framework.py))
   registers a subclass, when it is defined, into every live registry (`_live_registries`)
   and into `FrameworkSettings._registry`; with no registry built yet it queues the class in
   `_pending_global`.
2. `SettingsRegistry.__init__` → `_drain_pending_global()` ([registry.py](../packages/haywire-core/src/haywire/core/settings/registry.py))
   sets `FrameworkSettings._registry = self`, joins `_live_registries`, pops every queued
   class into itself and registers every known schema (`_known_schemas`).

So a schema reaches every registry, but `FrameworkSettings._registry` and `_pending_global`
are process globals any `SettingsRegistry()` rewrites. A test that builds one leaves them
changed unless something restores them: the autouse `_ambient_settings_registry` in
[tests/conftest.py](../tests/conftest.py) snapshots `di_context._settings_registry`,
`FrameworkSettings._registry` and `list(_pending_global)` and puts them back
(`_pending_global[:] = saved`).

## Which registry a bare bag reads

`LibrarySettings()` and `FrameworkSettings()` take the ambient settings registry when that
registry registered the class (`registry.get(cls.class_identity.registry_key) is cls`), and
none otherwise: the bag then reads its defaults and persists nothing, without an error. A bag
keeps the registry it got for as long as it lives, and holders cache theirs (the session
`SkinFactory` caches one skin per key, each with its `NodeSkinSettings()`).

In the studio one library system runs per process, so the ambient is its registry. In the
tests, a library system's `initialize()` makes its registry ambient:

- A test that builds a `SettingsRegistry()` for a bare bag calls `set_settings_registry(registry)`;
  the autouse fixture puts the previous ambient back. Building the registry alone binds
  nothing (symptom: the bag reads its default, or a `registry.set_global` never reaches it).
- A fixture of any scope that builds a library system wraps it in
  `_snapshot_ambient_di()`/`_restore_ambient_di()`. One wider than a test keeps its ambient
  context and sets it per test only (`farmhand_server`'s `_bound_to`, #672): left ambient, a
  skin or a bare `NodeSkinSettings()` built later reads the server's registry (symptoms:
  `test_port_row_depth_indent`, `-3 == -15`; `test_a_stored_node_skin_setting_still_applies`,
  `20 == 31`).
- A test whose graph or cards must use the session library system takes `own_ambient_di`,
  which points the ambient context, its settings registry included, at the session system.

Related: [project_di_context.md](project_di_context.md) (ambient DI uses module-level
globals, not ContextVar — same "global state persists across tests" family).
