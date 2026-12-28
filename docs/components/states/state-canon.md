---
serve: product
status: current
doc_template: canonical-example
scope: Read when a library keeps runtime data (connections, caches, devices, models) — AppState / SessionState, @state, on_enable / on_disable, ctx.app_data and ctx.data
see-also:
  - ../../architecture/session-and-state/session-and-state-arch.md
  - ../../guides/signals.md
  - ../settings/setting-canon.md
  - ../../haybale/haybale-canon.md
  - ../../reference/glossary.md
---

# State — Canonical Example

A **state** holds a library's runtime data: connections, caches, devices, loaded models,
anything neither saved like [settings](../settings/setting-canon.md) nor part of one
graph. The framework creates it when its library is enabled and drops it when the library
is disabled or reloads; editors, panels and workers look it up by its class. Its base
class picks its scope: an **app state** is one instance the whole app shares, every
session and every graph; a **session state** is one instance per browser session.

## The contract

| You write | What it is | Contract |
|---|---|---|
| the decorator | a label and a description | [`@state`](../../reference/api/state.md) |
| the class | app-wide or per session, by its base | [`AppState`](../../reference/api/AppState.md), [`SessionState`](../../reference/api/SessionState.md) |
| fields that notify | a write publishes a signal that editors redraw on | [`signal_field`](../../reference/api/signal_field.md) |
| a change on another thread | a signal published on the event loop | [`AppState.publish_threadsafe`](../../reference/api/AppState.md#publish_threadsafe) |
| lifecycle hooks | acquire and release resources | [`on_enable`](../../reference/api/LibraryState.md#on_enable), [`on_disable`](../../reference/api/LibraryState.md#on_disable) |
| a lookup | the instance, by class | [`SessionContext.app_data`](../../reference/api/SessionContext.md#app_data), [`SessionContext.data`](../../reference/api/SessionContext.md#data), [`ExecutionContext.app_data`](../../reference/api/ExecutionContext.md#app_data) |

A library registers its `states/` folder with
[`StateRegistry`](../../reference/api/StateRegistry.md) ([haybale](../../haybale/haybale-canon.md)).
Files a state keeps between runs go in [`library_storage_dir`](../../reference/api/library_storage_dir.md);
files a user should be able to place go in a volume, declared with
[`ensure_volume`](../../reference/api/ensure_volume.md) from `on_enable`
([volumes](../../architecture/volumes/volumes-arch.md)). How the container creates,
enables and reloads states: [session and state](../../architecture/session-and-state/session-and-state-arch.md).

## Examples

### An app state

```python
--8<-- "barn/haybale-testing/haybale_testing/states/example_cache.py:example_cache_state"
```

from: `ExampleCacheState` — registry_key: `haybale-testing:state:ExampleCacheState`

The cache reads its capacity from its library's settings in `on_enable`, and empties
itself in `on_disable`. `size` is a signal field: assigning it publishes a signal, in
every session, that an editor redraws on with `@redraw_on(ExampleCacheState.size)`.

### A session state

```python
--8<-- "barn/haybale-testing/haybale_testing/states/test_session_state.py:session_state"
```

from: `TestSessionState` — registry_key: `haybale-testing:state:TestSessionState`

Each session has its own instance, `ctx.data[TestSessionState]`.
`tests/barn/test_state_example.py` checks both: the app state enabled with its library
and shared by every lookup, its eviction and its `on_disable`, and two sessions holding
two session states but one app state.

### An app state that changes on another thread

```python
--8<-- "barn/haybale-models/haybale_models/states/models_state.py:models_changed_from_a_thread"
```

from: `ModelsState` — registry_key: `haybale-models:state:ModelsState`

The download queue, the file index and the fetch records call this listener from download
threads and while they hold their own locks. `publish_threadsafe` only schedules the signal
on the event loop, where the editors that subscribe to it redraw; it drops the signal while
no loop runs. A signal field is for a write on the event loop: its signal is published on
the writer's thread.

## Rules

- **Acquire in `on_enable()`, release in `on_disable()`.** `on_enable` runs once every
  library enabled with yours has registered its components, so settings, types and nodes
  are all readable; for a session state,
  [`self.session_id`](../../reference/api/SessionState.md#session_id) is set by then. Keep
  `__init__` cheap. Neither hook may call NiceGUI: no `ui.notify()`, no element, no
  `ui.timer()`.
- **Stopping the studio runs `on_disable`.** Every session is gone first, so every
  session state is already disabled; then the app states are disabled, a library's
  before those of the libraries loaded before it (a library disabled and enabled again
  while the studio ran keeps its place in that order). The event loop is stopping, and
  the hook runs on it: besides no NiceGUI, it waits for nothing the loop has to run (a
  `run_coroutine_threadsafe(...).result()` never returns), and what it schedules on the
  loop may never run. Keep it short: the studio's stop waits for whatever it waits for.
  One that raises is recorded in the error ledger, and the next state is still disabled.
- **A reload starts over.** Reloading the class disables the old instance and enables a
  new one: nothing carries over, and an expensive `on_enable` runs again.
- **Look a state up where you use it.** `ctx.app_data[Cls]` returns the current instance;
  one kept in an attribute is stale after a reload. `[Cls]` raises `KeyError` while the
  library is not enabled; use `.get(Cls)` where that is a normal case.
- **Assign a signal field; never change its value in place.** A write publishes unless
  the new value is the very object the field holds, so `self.devices.append(d)` tells
  nobody, and `self.devices = [*self.devices, d]` does ([signals](../../guides/signals.md#in-place-mutation-does-not-fire)).
- **Publish a change made on another thread with `publish_threadsafe`.** A download, a
  watcher or a device callback runs on its own thread, and NiceGUI may only be called from
  its event loop; [`publish_threadsafe`](../../reference/api/AppState.md#publish_threadsafe)
  hands the signal to the loop. A signal field assigned there would publish on that thread.
- **A worker reaches app states only.** `ExecutionContext` has `app_data` and no `data`:
  a graph runs for the whole app, not for one session.
- **A session state holds no library settings.** A
  [`LibrarySettings`](../../reference/api/LibrarySettings.md) field on a session state
  raises `TypeError` where the class is defined. Settings are app-wide: keep them on an
  app state.
- **Subclass `AppState` or `SessionState`, never `LibraryState`.** A direct subclass
  registers, but is never created.
