---
name: Constructing a SettingsRegistry() mutates global FrameworkSettings state
description: SettingsRegistry.__init__ is not side-effect-free — every construction repoints FrameworkSettings._registry and drains the module-level _pending_global queue into itself, so a throwaway registry silently steals framework-schema registration from the real one.
type: project
---

# Constructing a `SettingsRegistry()` mutates global FrameworkSettings state

**TL;DR:** `SettingsRegistry.__init__` is *not* side-effect-free. Every construction
repoints the class-level `FrameworkSettings._registry` at the new instance and
**drains** the module-level `_pending_global` queue into it. A throwaway registry
(e.g. a test fallback) therefore silently steals framework-schema registration from
whatever registry the app/session actually uses — and later-defined
`FrameworkSettings` subclasses register into the throwaway instead of the real one.

## The mechanism (spread across two files)

1. `FrameworkSettings.__init_subclass__` — [settings_framework.py:98-103](../packages/haywire-core/src/haywire/core/settings/settings_framework.py#L98)
   When a `FrameworkSettings` subclass (e.g. `NodeDefaultSkinSettings`, which owns
   `ui.node.default.skin.studio_skin`) is *defined*:
   - if `FrameworkSettings._registry is not None` → register into it immediately;
   - else → append the class to the module-level `_pending_global` list.

2. `SettingsRegistry.__init__` → `_drain_pending_global()` — [registry.py:132-142](../packages/haywire-core/src/haywire/core/settings/registry.py#L134)
   On *every* registry construction:
   - sets `FrameworkSettings._registry = self` (the class-level singleton pointer), and
   - **pops** every queued class out of `_pending_global` and registers it into `self`.

So `_pending_global` is a one-shot queue and `FrameworkSettings._registry` is a
process-global pointer. Both are rewritten by *any* `SettingsRegistry()` you build,
not just the "real" one.

## How it bites (the bug we hit)

A pytest autouse fixture installed a throwaway `SettingsRegistry()` as an ambient
fallback for DI-less tests. Constructing it drained `_pending_global` into the
throwaway and repointed `FrameworkSettings._registry` at it. After the fixture
discarded the throwaway, the real session registry no longer had those schemas —
symptom: `KeyError: 'Unknown setting: ui.node.default.skin.studio_skin'` in an
*unrelated* later test, only under full-suite ordering (passed in isolation).

## Since F21 (2026-10-04): schemas no longer go missing

`_known_schemas` (every schema by namespace) and `_live_registries` (a WeakSet of every
registry built) now make a schema reach every registry: one defined later registers into
each live registry, and a registry built later takes every known schema. The
`KeyError: Unknown setting` symptom above is fixed at the source. What remains true:
construction still repoints `FrameworkSettings._registry` (the registry a bare
`SomeFrameworkSettings()` instance binds to), so building a throwaway registry still
changes which registry those instances read and write.

## Don't

- Build a bare `SettingsRegistry()` "just to have one" in tests, tooling, or a
  second code path, expecting it to be inert. It hijacks framework-schema
  registration globally.

## Do

- Get the registry from DI (`get_settings_registry()` / the injector), which
  constructs exactly one and owns the drain.
- If a test genuinely must construct a throwaway registry, snapshot **all three**
  pieces of global state first and restore them in teardown:
  `di_context._settings_registry`, `FrameworkSettings._registry`, and
  `list(_pending_global)` (restore contents with `_pending_global[:] = saved`).
  This is what the `_ambient_settings_registry` autouse fixture in
  [tests/conftest.py](../tests/conftest.py) now does.

**Library settings classes carry the same back-reference.** `SettingsRegistry` writes
`cls._registry` on every `LibrarySettings` class it registers, so a bare `ImageSettings()`
binds to whichever registry registered the class last. Any second library system
(`LibrarySystemService.initialize()` on a fresh injector, as `test_di_wiring.py` does) repoints
every library settings class at a registry that dies with the test. Symptom: a later test that
writes a library setting through a bare constructor while a node reads it through the session
registry sees the old value (`test_library_default_reaches_node`: `assert 95 == 40`), only in
the full run and only when the session library system was built first. The
`_ambient_settings_registry` autouse fixture restores each class's back-reference too
(found 2026-11-05).

The autouse fixture covers one test only. A module- or session-scoped fixture that builds a
library system is set up before it, so the fixture snapshots the second system's state and
restores that. `farmhand_bare_server` (module scope, [tests/farmhand/conftest.py](../tests/farmhand/conftest.py))
left every library settings class on its dead registry after its module: same symptom, on
whichever xdist worker ran `test_bare_studio.py` before the image tests (2026-11-18).
`_snapshot_ambient_di()`/`_restore_ambient_di()` in [tests/conftest.py](../tests/conftest.py)
now carry the back-references with the other DI globals: a fixture that builds a library
system at any scope snapshots with them.

A session-scoped one restores only when the session ends. `farmhand_server` used to leave every
library settings class on its registry for the rest of the worker's run, because the server's
own tools read bare `HaystackSettings()` while they handle a request. A cached object that
binds a settings instance when it's built keeps that registry: the session `SkinFactory`
caches each skin, and `NodeSkin.__init__` builds `NodeSkinSettings()` (symptom:
`test_port_row_depth_indent`, `-3 == -15`, #651). A bare read did too (symptom:
`test_a_stored_node_skin_setting_still_applies`, `20 == 31`, #672), each only when worksteal
put a farmhand test before it on one worker, after the session library system was built.

The server only needs its bindings while a request is handled, and requests come only from
tests that take it. So `_make_server` now snapshots the server's bindings once it has started,
puts the previous ones back at once, and the function-scoped `farmhand_server` /
`farmhand_bare_server` fixtures set them for their test only (`_bound_to`, 2026-12-25). A
fixture of a wider scope that builds a library system does the same: keep its bindings and
put them in place per test, never leave them ambient past the test that built it.
`own_ambient_di` still points the back-references at the session registry along with the
ambient DI globals, for a test that draws cards through the session factory after some other
test left a second system ambient.

Related: [project_di_context.md](project_di_context.md) (ambient DI uses module-level
globals, not ContextVar — same "global state persists across tests" family).
