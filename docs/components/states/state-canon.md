---
serve: product
status: draft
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

## 1. What it solves

A **state** class is library-owned runtime data — the live, volatile slot in haywire's architecture. As a library author, you declare a Python class that holds connections, caches, device handles, ML models, or any other runtime structure that doesn't fit settings (which are persisted), graph variables (which are per-graph), or session UI fields (which are per-session UI selection state). The framework instantiates it once per scope, owns its lifecycle, and exposes the instance through a uniform class-keyed access pattern on both [`SessionContext`](../../reference/api/SessionContext.md) (UI side) and [`ExecutionContext`](../../reference/api/ExecutionContext.md) (node-execution side).

There are two scopes, picked by **base class** (not by config string or decorator parameter):

- **[`AppState`](../../reference/api/AppState.md)** — one instance, shared across the entire app (every browser session, every VM execution).
- **[`SessionState`](../../reference/api/SessionState.md)** — one instance per active UI session.

```text
class LibraryState:               ← abstract marker — never directly subclassed by users
    ...
class AppState(LibraryState):     ← one instance, app-global
class SessionState(LibraryState): ← one instance per session
```

**Mental rule: scope = base class.** Inheritance picks multiplicity. No `scope=`, no namespace string. Pick [`AppState`](../../reference/api/AppState.md) if every session and every flow should see the same instance; pick [`SessionState`](../../reference/api/SessionState.md) if each browser tab should get its own.

## 2. How it fits

```text
Author declares                Library registers              Container instantiates
─────────────────              ─────────────────              ──────────────────────
@state(label='...')            @library(id='midi'):           LibraryStateContainer
class MidiPool(AppState):        register_components(self):     observes registry
   devices = signal_field(        self.add_folder_to_             lifecycle events:
     [])                            registry(                    on register: cls() →
   def on_enable(self): ...           folder=base/'state',         store → on_enable()
   def on_disable(self): ...          registry_cls=                on unregister:
                                      StateRegistry)        on_disable() → drop

Worker / panel reads
────────────────────
ctx.app_data[MidiPool]   ─► O(1) lookup in app pool       (AppState)
ctx.data[TimelineCursor] ─► O(1) lookup in session pool   (SessionState; SessionContext only)
```

Three architectural slots state fills, distinct from anything else:

| Concern | Slot |
|---|---|
| Persistent app/library config | [`LibrarySettings`](../../reference/api/LibrarySettings.md), `FrameworkSettings` ([components/settings](../settings/setting-canon.md)) |
| Per-graph state | `graph.variables` |
| Per-flow execution state | [`ExecutionContext.local_ctx`](../../reference/api/ExecutionContext.md#local_ctx) |
| External system inputs to a flow | [`ExecutionContext.global_ctx`](../../reference/api/ExecutionContext.md#global_ctx) |
| Per-session UI selection state | [`SessionContext`](../../reference/api/SessionContext.md) signal fields |
| **App-global library runtime state** | **[`AppState`](../../reference/api/AppState.md)** |
| **Per-session library runtime state** | **[`SessionState`](../../reference/api/SessionState.md)** |

**Boundaries.** Framework mechanics — registry events, container subscription, hot-reload coordination, lifecycle ordering — live in [architecture/session-and-state](../../architecture/session-and-state/session-and-state-arch.md). The [`LibrarySettings`](../../reference/api/LibrarySettings.md) system that AppState compositions sometimes wrap lives in [components/settings](../settings/setting-canon.md). The `Library` class that registers state folders lives in [haybale-canon](../../haybale/haybale-canon.md).

## 3. Important concepts

**The [`@state`](../../reference/api/state.md) decorator.** Optional but recommended — sets `class_identity` and label metadata. Undecorated [`AppState`](../../reference/api/AppState.md)/[`SessionState`](../../reference/api/SessionState.md) subclasses still work (the registry derives `class_identity` at registration time as a fallback), but use [`@state`](../../reference/api/state.md) when you want explicit `label=`, `description=`, or `registry_id=`.

```python
from haywire.api.workbench import AppState, SessionState, signal_field, state

@state(label='MIDI Pool')
class MidiPool(AppState): ...
```

The decorator does **not** carry a scope parameter. Scope is determined by which base class you inherit from.

**Lifecycle hooks (both scopes).**

| Hook | When | Purpose |
|---|---|---|
| `on_enable(self)` | After construction, after `self.session_id` is stamped (SessionState) | Acquire resources — open sockets, scan hardware, instantiate a [`LibrarySettings()`](../../reference/api/LibrarySettings.md) |
| `on_disable(self)` | Before destruction (library disable, hot-reload teardown, session detach) | Release resources — close handles, stop threads |

Both are optional and duck-typed. If absent, the framework skips them silently.

**Do not call NiceGUI from `on_enable`.** No `ui.notify()`, no element creation, no `ui.timer()`. The hook runs in a worker thread - detached from the nicegui's base thread.

**Reactivity is opt-in via [`signal_field()`](../../reference/api/signal_field.md).** Plain attributes are not reactive — `devices: dict = {}` is a normal Python dict. `devices: list = signal_field([])` is a signal-emitting cell that re-renders subscribed UI panels when it's assigned a new value.

```python
class MidiPool(AppState):
    devices: list = signal_field([])        # signal-emitting — UI re-renders on assignment
    connections: dict[str, Connection] = {}  # plain — not reactive
    _lock = threading.Lock()                 # plain
```

**Class-keyed access only.** Both contexts expose state through generic-typed namespaces:

```python
# SessionContext (panels, editors)
ctx.app_data[MidiPool]            # AppState lookup
ctx.data[TimelineCursor]          # SessionState lookup (SessionContext-only)

# ExecutionContext (workers)
exec_ctx.app_data[MidiPool]       # AppState only — exec has no session
# exec_ctx.data does not exist (graphs run app-globally, not per session)
```

`__getitem__` raises `KeyError` if the class isn't registered; `.get(Cls)` returns `None`. Use `__getitem__` when the dependency is part of your contract; use `.get` when absence is a valid runtime state.

There is **no string-keyed access** (`ctx.app_data.midi`) and **no namespace= kwarg**. The class is the unambiguous identifier; type-checkers infer the correct return type from the class argument.

**[`SessionContext`](../../reference/api/SessionContext.md) has both, [`ExecutionContext`](../../reference/api/ExecutionContext.md) has only `app_data`.** This is honest about the architecture: node graphs run app-globally — the VM has no notion of which UI session triggered execution. So:

| Context | `ctx.app_data` | `ctx.data` |
|---|---|---|
| [`SessionContext`](../../reference/api/SessionContext.md) (UI) | yes — `AppDataNamespace` | yes — `SessionDataNamespace` |
| [`ExecutionContext`](../../reference/api/ExecutionContext.md) (workers) | yes — `AppDataNamespace` | does not exist |

Type-checker enforces the asymmetry: `exec_ctx.data` is an `AttributeError` at runtime and a type error at check time.

**The "look up at access site" idiom.** Always re-resolve through `ctx.app_data[Cls]` rather than caching a long-lived reference, especially in panels and persistent helpers — hot-reload swaps the instance, and a captured reference goes stale.

```python
# Recommended — re-resolves on each access
def draw(self, ctx, layout):
    pool = ctx.app_data[MidiPool]
    with layout:
        for device in pool.devices:
            hui.label(device.name)

# Acceptable inside a short worker body — captured once
def worker(self, exec_ctx):
    pool = exec_ctx.app_data[MidiPool]
    pool.send(self.value('message'))

# AVOID — stale after hot-reload
class MyPanel(BasePanel):
    def __init__(self, ctx):
        self.pool = ctx.app_data[MidiPool]   # don't
```

**Folder convention and registration order.** State classes go in the library's `states/` folder; register that folder with [`StateRegistry`](../../reference/api/StateRegistry.md) in `register_components()`. The folder scan picks up both [`AppState`](../../reference/api/AppState.md) and [`SessionState`](../../reference/api/SessionState.md) subclasses in one pass.

**Recommended scan order in `register_components()`:** `settings → state → nodes / panels / editors / themes`. This mirrors the framework's hot-reload propagation chain (`SettingsRegistry → StateRegistry → NodeRegistry`, [`PanelRegistry`](../../reference/api/PanelRegistry.md), [`EditorRegistry`](../../reference/api/EditorRegistry.md)). Following the same order at first-load keeps initial-load aligned with hot-reload, so an [`AppState`](../../reference/api/AppState.md) whose `on_enable` reads a [`LibrarySettings()`](../../reference/api/LibrarySettings.md) value finds the schema already wired.

**`session_id` on SessionState.** Stamped by the container *between* `cls()` and `on_enable`. Read it in `on_enable` or later — `__init__` runs before stamping:

```python
class TimelineCursor(SessionState):
    position: float = signal_field(0.0)

    def on_enable(self):
        # self.session_id is now available (str) — set by the container
        load_cursor_for(self.session_id)
```

**Composing [`LibrarySettings`](../../reference/api/LibrarySettings.md) inside [`AppState`](../../reference/api/AppState.md).** Recommended pattern for state with persisted, user-tweakable knobs (poll rate, port, cache size). Both `__init__` and `on_enable` are safe instantiation sites — the container will not call either before the owning library's `enable()` has finished registering its [`LibrarySettings`](../../reference/api/LibrarySettings.md) classes (see [settings: startup timing](../settings/setting-canon.md#where-you-can-construct-it)). The `on_enable` placement is preferred as a matter of code discipline: it groups every resolved dependency (`SessionManager`, workspace root, settings) at one lifecycle point, makes the field types non-`Optional`-by-convention symmetric across all deps, and keeps `__init__` cheap.

Class body instantiation is unsafe — at module import time the [`SettingsRegistry`](../../reference/api/SettingsRegistry.md) may not exist yet.

**[`SessionState`](../../reference/api/SessionState.md) is prohibited from composing [`LibrarySettings`](../../reference/api/LibrarySettings.md).** Per-session state shouldn't read persisted singleton settings — if both apply to the same concern, hold the settings on a sibling [`AppState`](../../reference/api/AppState.md) and reference it through `ctx.app_data[...]`.

**Hot-reload semantics.** Implemented as `disable + enable`:

1. `on_disable` runs on the *old* instance against the *old* class.
2. Class is swapped.
3. `on_enable` runs on a *new* instance against the *new* class.

In-flight state is lost. If `on_enable` is expensive (warming a cache, scanning hardware), reload pays that cost again — by design. The alternative (state migration across class versions) is a class of bug we are not building.

**Imports** (verified against codebase 2026-05):

```python
from haywire.api.workbench import (
    LibraryState,           # abstract marker — never subclassed by users
    AppState,               # concrete app-scoped base
    SessionState,           # concrete per-session base
    state,                  # decorator
    StateRegistry,   # for register_components()
)
from haywire.api.workbench import signal_field
```

**Per-library persistent storage.** If your [`AppState`](../../reference/api/AppState.md) needs to read or write files that should survive across sessions (a cache, a database, saved state), use [`library_storage_dir(__name__)`](../../reference/api/library_storage_dir.md) from `haywire.core.storage`. It returns (and lazily creates) `~/.haywire/db/<your_top_package>/` — a directory that belongs to your library and is never touched by the framework on uninstall. The folder is named after the top-level **module** (`haybale_marketplace`), never the distribution (`haybale-marketplace`).

```python
from haywire.api import library_storage_dir

class MyState(AppState):
    def on_enable(self) -> None:
        self._db_dir = library_storage_dir(__name__)   # ~/.haywire/db/haybale_mylib/
        self._cache_file = self._db_dir / "cache.json"
```

Pass `__name__` — the same idiom as `logging.getLogger(__name__)`. The top-level package is derived automatically (`haybale_mylib.states` → `haybale_mylib`). The directory is created on first call and the call is idempotent. Do **not** call it in `__init__` — `on_enable` is the right lifecycle point, consistent with all other resolved dependencies.

**A library that needs a volume.** If your library reads or writes files that users should be able to place (model weights, a scan folder), give it a volume: call [`ensure_volume`](../../reference/api/ensure_volume.md) from `on_enable`. It adds the volume to `~/.haywire/volumes.toml` only when the key is absent, so it never overrides where the user moved it, and it never creates the folder. Graphs then refer to files as `(volume key, relative)`; see [volumes](../../architecture/volumes/volumes-arch.md).

```python
from haywire.api.workbench import AppState, state
from haywire.api import ensure_volume, library_storage_dir


@state
class ModelsState(AppState):
    def on_enable(self) -> None:
        ensure_volume(
            "haybale-models:volume:models",
            label="Models",
            description="Models on this machine",
            location=library_storage_dir(__name__) / "models",  # suggested; the user may move it
        )
```

## 4. One comprehensive example

A library `haybale_midi` that exercises both scopes: an [`AppState`](../../reference/api/AppState.md) (`MidiPool`) holding live device handles plus a composed [`LibrarySettings`](../../reference/api/LibrarySettings.md) for poll rate, and a [`SessionState`](../../reference/api/SessionState.md) (`MidiSelection`) tracking which device the active session has picked. Plus a panel and a worker reading both.

```python
# haybale_midi/states/midi_pool.py — AppState

from haywire.api.workbench import AppState, signal_field, state

# Companion settings (covered in components/settings/setting-canon.md).
# Lives in the same library so on_enable can find the wired registry.
from haybale_midi.settings import MidiSettings

@state(label='MIDI Device Pool')
class MidiPool(AppState):
    """App-global pool of live MIDI devices. One instance shared across
    every session and every flow."""

    devices: list = signal_field([])          # signal-emitting — UI rerenders on assignment
    connections: dict[str, "Connection"] = {}  # plain — not reactive
    config: MidiSettings | None = None         # holds composed settings instance

    def on_enable(self) -> None:
        # Instantiate AFTER SettingsRegistry has wired MidiSettings._registry.
        # By the time on_enable fires, every LibrarySettings class registered
        # by this library is fully wired.
        self.config = MidiSettings()

        if self.config.auto_connect.value:
            self.devices = scan_midi_devices(
                rate_hz=self.config.poll_rate.value,
            )

    def on_disable(self) -> None:
        # Release resources before the instance is dropped from the pool.
        for conn in self.connections.values():
            conn.close()
        self.connections.clear()
        self.devices = []
```

```python
# haybale_midi/states/midi_selection.py — SessionState

from haywire.api.workbench import SessionState, signal_field, state

@state(label='MIDI Selection (session)')
class MidiSelection(SessionState):
    """Per-session state — each browser session has its own selected
    device and per-session preferences."""

    selected_device_id: str = signal_field("")
    preferred_channel: int = signal_field(1)

    def on_enable(self) -> None:
        # session_id is stamped by the container BEFORE on_enable fires
        # — safe to read here. Not safe in __init__.
        load_session_prefs(self.session_id)

    def on_disable(self) -> None:
        # Persist any session preferences before the session is detached.
        save_session_prefs(self.session_id, self.preferred_channel)
```

```python
# haybale_midi/__init__.py — registration in register_components

from pathlib import Path

from haywire.api import BaseLibrary, SettingsRegistry, library
from haywire.api.workbench import StateRegistry
from haywire.api import NodeRegistry

@library(
    id='midi',
    label='MIDI',
    file_watcher=True,
)
class Library(BaseLibrary):
    def register_components(self):
        base = Path(__file__).parent

        # Recommended scan order: settings → state → nodes / panels / etc.
        # Mirrors the framework's hot-reload propagation chain so first-
        # load and reload paths agree.
        self.add_folder_to_registry(
            folder_path=str(base / 'settings'),
            registry_cls=SettingsRegistry,
        )
        self.add_folder_to_registry(
            folder_path=str(base / 'state'),
            registry_cls=StateRegistry,
        )
        self.add_folder_to_registry(
            folder_path=str(base / 'nodes'),
            registry_cls=NodeRegistry,
        )
        # ... panels, editors, themes ...

    def validate(self) -> bool:
        return True
```

```python
# haybale_midi/panels/device_list.py — UI side reading both scopes

from haywire.api.workbench import BasePanel, panel

@panel(surface=GraphInspector, label='MIDI Devices')
class MidiDeviceListPanel(BasePanel):
    def draw(self, ctx, layout):
        # AppState — same instance for everyone
        pool = ctx.app_data[MidiPool]

        # SessionState — this session's selection
        selection = ctx.data[MidiSelection]

        for device in pool.devices:
            row = layout.row()
            row.label(device.name)
            if device.id == selection.selected_device_id:
                row.label('✓ selected')
            else:
                row.button('Select', on_click=lambda d=device:
                    setattr(selection, 'selected_device_id', d.id))
```

```python
# haybale_midi/nodes/midi_send.py — Execution side

from haywire.api import ExecutionContext

@node(label='MIDI Send')
class MidiSendNode(BaseNode):
    def init(self):
        self.add(STRING.as_inlet('device_id'))
        self.add(INT.as_inlet('note'))

    def worker(self, exec_ctx: ExecutionContext, device_id: str, note: int):
        # AppState — workers can read this; same pool every flow sees
        pool = exec_ctx.app_data[MidiPool]

        # NOT possible: exec_ctx.data — ExecutionContext has no session.
        # Graphs run app-globally; if a node needs session-keyed data,
        # the orchestrating panel must pass it in via the ExecutionContext
        # global_ctx mechanism (see [architecture/execution]).

        if device_id in pool.connections:
            pool.connections[device_id].send_note(note)
```

What this example exercises:

| Concept | Where |
|---|---|
| [`AppState`](../../reference/api/AppState.md) for app-global single-instance state | `MidiPool` |
| [`SessionState`](../../reference/api/SessionState.md) for per-session state | `MidiSelection` |
| [`@state(label=...)`](../../reference/api/state.md) decorator | both classes |
| [`signal_field()`](../../reference/api/signal_field.md) for reactive attributes | `devices`, `selected_device_id` |
| Plain attributes for non-reactive state | `connections: dict` |
| `on_enable` / `on_disable` lifecycle hooks | both classes |
| Composing [`LibrarySettings`](../../reference/api/LibrarySettings.md) inside [`AppState`](../../reference/api/AppState.md) | `MidiPool.config = MidiSettings()` |
| Instantiating [`LibrarySettings`](../../reference/api/LibrarySettings.md) in `on_enable`, not `__init__` | `MidiPool.on_enable` |
| Reading `self.session_id` in `on_enable` (post-stamp) | `MidiSelection.on_enable` |
| Recommended folder scan order in `register_components` | `Library.register_components` |
| `ctx.app_data[Cls]` from a panel | `MidiDeviceListPanel.draw` |
| `ctx.data[Cls]` from a panel (SessionContext-only) | `MidiDeviceListPanel.draw` |
| `exec_ctx.app_data[Cls]` from a worker | `MidiSendNode.worker` |
| No `exec_ctx.data` — workers can't reach SessionState | `MidiSendNode.worker` (commented) |

For the framework mechanics — [`StateRegistry`](../../reference/api/StateRegistry.md), `LibraryStateContainer`, registry events, hot-reload pipeline, lifecycle ordering — see [architecture/session-and-state](../../architecture/session-and-state/session-and-state-arch.md).

---

## Quick reference

### Authoring checklist

- [ ] Pick scope: [`AppState`](../../reference/api/AppState.md) (one global) or [`SessionState`](../../reference/api/SessionState.md) (one per session)
- [ ] [`@state(label='...')`](../../reference/api/state.md) decorator (optional but recommended)
- [ ] Inherit from chosen base; never inherit from [`LibraryState`](../../reference/api/LibraryState.md) directly
- [ ] Use [`signal_field()`](../../reference/api/signal_field.md) for fields that should drive UI re-renders; plain attributes otherwise
- [ ] Implement `on_enable` / `on_disable` for resource lifecycle (both optional)
- [ ] Place file in `states/` folder; register the folder via [`StateRegistry`](../../reference/api/StateRegistry.md) in `register_components`
- [ ] For SessionState: read `self.session_id` in `on_enable` (not `__init__`)
- [ ] For AppState composing settings: instantiate [`LibrarySettings()`](../../reference/api/LibrarySettings.md) in `on_enable` (not class body or `__init__`)

### Imports

```python
from haywire.api.workbench import (
    AppState,
    StateRegistry,
    SessionState,
    signal_field,
    state,
)
```

### Access patterns

| From a… | AppState lookup | SessionState lookup |
|---|---|---|
| Panel ([`SessionContext`](../../reference/api/SessionContext.md)) | `ctx.app_data[Cls]` | `ctx.data[Cls]` |
| Worker ([`ExecutionContext`](../../reference/api/ExecutionContext.md)) | `exec_ctx.app_data[Cls]` | not available |

Use `[Cls]` when the dependency is required (raises `KeyError`); `.get(Cls)` when absence is valid (returns `None`).

### Common pitfalls

| Pitfall | Why it matters |
|---|---|
| Inheriting from [`LibraryState`](../../reference/api/LibraryState.md) directly | The marker is excluded by the registry filter; nothing is registered |
| Reading `self.session_id` in `__init__` | Not stamped yet — read in `on_enable` or later |
| Instantiating [`LibrarySettings()`](../../reference/api/LibrarySettings.md) at class/module body | [`SettingsRegistry`](../../reference/api/SettingsRegistry.md) may not exist at import time — crashes with a `None` registry |
| Caching `ctx.app_data[Cls]` in a long-lived `__init__` | Reference goes stale on hot-reload |
| Composing [`LibrarySettings`](../../reference/api/LibrarySettings.md) inside a [`SessionState`](../../reference/api/SessionState.md) | Prohibited — per-session state must not read persisted settings |
| Trying `exec_ctx.data` in a worker | Doesn't exist — graphs run app-globally |
