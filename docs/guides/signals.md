---
status: draft
doc_template: guide
scope: Authoring signals — signal_field for reactive state, hand-authored Signal/CommandSignal subclasses for payload-carrying events. Subscription via @redraw_on / @react_on. Hot-reload dependency rule.
see-also:
  - ../components/states/state-canon.md
  - ../architecture/studio/studio-arch.md
  - ../architecture/session-and-state/session-and-state-arch.md
---

# Signals — authoring guide

A **signal** is anything that flows on the per-session bus. Editors and panels subscribe; writes trigger handlers. There are two equally first-class ways to author a signal:

1. **`signal_field`** — declare a field on a host class; assignment emits.
2. **Hand-authored `Signal` subclass** — declare a class; emit explicitly via `session.publish(...)`.

Both paths produce signals that travel on the same `SignalBus`, are subscribed via the same `@redraw_on` / `@react_on` decorators, and follow the same hot-reload semantics. Picking between them is about *how the signal is shaped*, not *what it does*.

## Two equal authoring paths

| Aspect            | `signal_field`                                       | Hand-authored `Signal` subclass                  |
| ----------------- | ---------------------------------------------------- | ------------------------------------------------ |
| What you author   | A field on a `SignalSource` subclass                 | A class in your module                           |
| Emit trigger      | Bare attribute assignment (`ctx.active_file = path`) | Explicit `session.publish(signal_instance)`      |
| Payload           | None — handler reads the field back                  | Whatever fields you declare on the dataclass     |
| Subscription key  | The field reference (`SessionContext.active_file`)   | The class (`SelectionMoved`)                     |
| Cross-session     | Derived from host class scope (AppState broadcasts)  | Set `cross_session: ClassVar[bool] = True`       |

The decorators, the bus, the dispatch order, and the handler protocol are identical for both. You can mix them freely in one `@redraw_on(...)`.

## When to use which

Use **`signal_field`** when:

- A single value changed and "just look again" is the right semantic.
- You'd otherwise pair a field with a sibling event class (`active_file` + `ActiveFileMoved`).
- The host class already exists (`SessionContext`, your `SessionState`, your `AppState`).

Use a **hand-authored Signal** when:

- The signal carries payload that *isn't a field value* — a delta (`NodesMutated(added=..., removed=...)`), a reason (`SelectionMoved(reason="undo")`), a transient input (`KeyPressed(key="Esc")`).
- The fact is coarse-grained and modeling it as per-field writes would produce signal storms during a multi-step operation (`HaystackReloaded`, `LibraryCatalogChanged`, `GraphDataMutated`).
- You're modeling an imperative — "do X" — rather than an observation. Use `CommandSignal` for these (`Reveal`, `Close`, `BroadcastClose`).

## Path 1: `signal_field`

### Hosts

`signal_field` works on the three `SignalSource` subclasses:

| Host             | Instance cardinality        | Emit cardinality           |
| ---------------- | --------------------------- | -------------------------- |
| `SessionContext` | one per session             | this session's bus         |
| `SessionState`   | one per session per class   | this session's bus         |
| `AppState`       | one, shared across sessions | broadcast to every session |

A reader sees `class HaystackState(AppState):` and knows signal fields on it reach every session — the same way they know `ctx.app_data[HaystackState]` returns a shared instance. No flag at the field site re-states this; the base class already does.

### Declaring

```python
from haywire.api.workbench import signal_field

class EditState(SessionState):
    active_node: Optional[NodeWrapper] = signal_field(None)
    selected_nodes: set[str] = signal_field(set())
```

The annotation describes instance-level access — the value, not a wrapper. `signal_field(initial)` takes only the initial value. No signal class, no path argument, no flags.

Identical shape on `SessionContext`:

```python
class SessionContext(SignalSource):
    active_file: Optional[Path] = signal_field(None)
```

And on `AppState` — the only difference is emit cardinality (writes broadcast to every session):

```python
class HaystackState(AppState):
    active_haystack: Optional[HaystackInfo] = signal_field(None)
```

Mutable defaults (`set()`, `[]`) are deep-copied per instance.

### Reading and writing

```python
# Read — bare attribute.
path = ctx.active_file

# Write — bare attribute. Emits a signal if the value changed.
ctx.active_file = new_path

# Identity-equal writes are no-ops. No signal fires.
ctx.active_file = ctx.active_file  # silent
```

No `.value` anywhere.

### Accessing state from a session

`SessionContext` exposes two scope-bound proxies. Reads look the same regardless of host scope:

```python
# SessionContext — flat attribute on ctx.
path = ctx.active_file

# SessionState — per-session library state, scoped to this session.
node = ctx.data[EditState].active_node

# AppState — app-global library state, shared across all sessions.
haystack = ctx.app_data[HaystackState].active_haystack
```

Writes look the same too — `ctx.data[EditState].active_node = wrapper` emits to this session; `ctx.app_data[HaystackState].active_haystack = info` broadcasts to every session.

The asymmetry between subscription key (`EditState.active_node`) and read path (`ctx.data[EditState].active_node`) is intentional: the subscription key points at the field's *identity*; the read path goes through the namespace that encodes *scope*.

### Change detection: identity, not equality

The descriptor short-circuits on **identity** (`is`), not equality (`==`):

```python
if value is current:
    return
```

Same object suppresses; fresh object fires. Predictable across every value type — including wrappers, NaN, and rich types whose `__eq__` raises (numpy, pandas, torch).

This means wrapper re-binding fires correctly. For example, after a library is hot-reloaded:

```python
old = ctx.active_library          # LibraryInfo("foo", "1.0") — v1
new = LibraryInfo("foo", "1.0")   # same content, fresh instance — v2

old == new                        # True  (dataclass eq)
old is new                        # False (different objects)

ctx.active_library = new
# `new is old` → False → fires. Subscribers re-read and rebind to v2.
```

If the short-circuit were `==`-based, this assignment would skip silently. `active_library` on `SessionContext` is exactly this pattern.

### In-place mutation does not fire

Signal fields follow Python reference semantics. Reassignment fires; mutation through the existing reference does not.

```python
# Fires — new object assigned.
edit.selected_nodes = edit.selected_nodes | {"new"}

# Silent — mutates the existing set in place.
edit.selected_nodes.add("new")
```

Mutating-then-reassigning is the explicit pattern when an emit is needed:

```python
new_set = edit.selected_nodes | {"new"}
edit.selected_nodes = new_set
```

## Path 2: Hand-authored `Signal` subclass

### Declaring

Inherit `Signal` for observations or `CommandSignal` for imperatives. Both are frozen dataclasses with `kw_only=True`:

An observation carries only what a subscriber cannot look up for itself. `SelectionMoved` deliberately carries **no** payload — subscribers read the current selection off the owning library's `SessionState`, so the signal cannot go stale relative to the state it announces:

```python
--8<-- "packages/haywire-core/src/haywire/core/signals/vocabulary.py:selection_moved"
```

An imperative names its target. `Reveal` takes the **editor class**, not a string key — so a typo is a `NameError` at import rather than a silently dropped command, and the AppShell can read `class_identity.default_slot` straight off it:

```python
--8<-- "packages/haywire-core/src/haywire/core/signals/vocabulary.py:reveal"
```

Naming the class means importing it, which a publisher cannot always do: `haywire-core` may never import a barn library. So `Reveal` is one member of a family rooted at `RevealSignal`, which carries `binding_id` and `label` and *nothing* about which editor. Subclasses that name no editor (`RevealComponentSource`, `RevealComponentDocs`, `RevealSource`, `RevealAddVolume`) are claimed by whichever editor class declares `@reveal_on` for them — the publisher describes *what* to show, the editor decides that it is the one to show it. See [components/editors](../components/editors/editor-canon.md#3-important-concepts) for the decorator and its hook contract.

`Signal` and `CommandSignal` both carry the `cross_session: ClassVar[bool] = False` flag from `Signal`. Override on a subclass to opt into cross-session broadcast:

```python
--8<-- "packages/haywire-core/src/haywire/core/signals/vocabulary.py:library_catalog_changed"
```

### Emitting

Publish through the session bus:

```python
# Inside an editor / panel / handler with a Session reference.
# Write the state first, then announce it — SelectionMoved carries no
# payload, so subscribers read ctx.data[...] to see what changed.
ctx.data[EditState].active_node = node_wrapper
ctx.session.publish(SelectionMoved())
```

`Session.publish` routes the signal based on the class's `cross_session` flag — local signals go to this session's own bus, cross-session signals delegate to `SignalDispatcher.broadcast` which dispatches to every registered **peer** (including the originator).

`publish` / `subscribe` are not `Session`'s own — they come from `SignalPeer`, and a `Session` is one *kind* of peer (the browser-tab kind). Non-browser peers — an agent-facing MCP host, a CLI, a headless embedding — join the same fan-out without a `WorkspaceManager` or a `SessionContext`. Nothing in `haywire.core.signals` imports NiceGUI or knows a browser exists.

`CommandSignal` subclasses travel the same way. The AppShell subscribes to each command type and routes it (e.g. `Reveal` opens the editor in its default slot).

### Before you declare one: the framework vocabulary

Check this list first. It is **not** a catalogue of every signal in a running app — any library may declare its own, and most do. It is the set defined by the framework in `haywire.core.signals.vocabulary`, which is the set every library can rely on being present. Reaching for one of these instead of inventing a near-duplicate is what keeps subscribers from having to listen for two signals that mean the same thing.

**Observations** — "X happened"; fan-out, anyone may subscribe:

| Signal | Means | Cross-session |
| --- | --- | --- |
| `ActiveGraphMoved` | The active graph moved | — |
| `SelectionMoved` | Node/edge selection moved on the canvas | — |
| `RevealGraphInstance` | "Is this graph yours? If so, select this node/edge." Every open subscriber self-matches | — |
| `GraphDataMutated` | Graph contents changed (nodes, edges, props) | ✅ |
| `GraphUnsavedChanged` | A graph's unsaved state changed and nothing else a panel draws did (a value edit on a saved graph); unsaved markers subscribe to it | ✅ |
| `LibraryCatalogChanged` | Installed-library set/state changed | ✅ |
| `ErrorLogged` | A new error was recorded in the process-wide ledger | ✅ |
| `ErrorLedgerChanged` | A ledger entry's triage state changed (seen/deleted) | ✅ |
| `VolumesChanged` | The volumes file changed (a volume added, edited, removed or reset); subscribers re-read `list_volumes()` | ✅ |

**Imperatives** — "do Y"; conventionally one subscriber (the AppShell):

| Signal | Means | Cross-session |
| --- | --- | --- |
| `Reveal` | Bring a **named** editor to the front in its default slot | — |
| `RevealComponentSource` | "Show this component's code" — a registry key, no editor named | — |
| `RevealComponentDocs` | "Show this component's docs" — same shape, different claimant | — |
| `RevealSource` | "Open this file" — `binding_id` *is* the path, no editor named | — |
| `RevealAddVolume` | "Let the user add this volume" — the Volumes editor's Add dialog, filled in; the user adds or cancels | — |
| `Close` | Close every tab bound to `binding_id`, this session | — |
| `BroadcastClose` | Same, but every session — for facts, not clicks | ✅ |

**Editor commands** — `EditorCommand` subclasses: "do Y in the editor bound to `binding_id`". A key press publishes one; only the wrapper of that binding delivers it, and only when the session's principal holds the command's `requires` tier ([ADR 0050](../adr/0050-keyboard-commands-are-editor-addressed-command-signals.md)):

| Signal | `command_id` | Default keys | Access |
| --- | --- | --- | --- |
| `Copy` | `copy` | `Mod+C` | view |
| `Cut` | `cut` | `Mod+X` | edit |
| `Paste` | `paste` | `Mod+V` (from the browser's `paste` event; carries `text`) | edit |
| `Duplicate` | `duplicate` | `Mod+D` | edit |
| `Delete` | `delete` | `Delete`, `Backspace` | edit |
| `Undo` | `undo` | `Mod+Z` | edit |
| `Redo` | `redo` | `Mod+Shift+Z`, `Mod+Y` | edit |
| `SelectAll` | `select_all` | `Mod+A` | view |
| `Save` | `save` | `Mod+S` (also from a focused text field) | edit |

`Mod` is Cmd on macOS and Ctrl elsewhere. A command that does not apply in the target editor does nothing. A key whose command needs a tier the principal lacks does not reach the browser either: the studio shows "‹Label› needs ‹tier› access" instead.

Two pairs look similar and are not interchangeable:

- **`ErrorLogged` vs `ErrorLedgerChanged`** — the first fires only when a *new* error arrives (so it drives toasts and unseen badges); the second fires on triage mutations. Keying a "new error" indicator off the second makes it flash when the user marks something as read.
- **`Close` vs `BroadcastClose`** — use `Close` for a session-local decision (this user dismissed a dialog) and `BroadcastClose` only when the underlying entity is gone for *everyone*.

!!! note "Three of these are not exported from the package root"
    `RevealGraphInstance`, `ErrorLogged`, and `ErrorLedgerChanged` are absent from `vocabulary.__all__` despite being used across the codebase. Import them from `haywire.core.signals` as usual — the omission is in `__all__`, not the module.

### Navigating the studio with `Reveal`

The most common `Reveal` use is not "open an editor" on its own — it is **point an editor at something and make sure the user is looking at it**. Those are two steps, and doing only the first is a common bug: the panel updates correctly while collapsed, and the user sees nothing happen.

`open_component_source` — function in `studio:editor:error_navigation`

```python
--8<-- "barn/haybale-studio/haybale_studio/editors/error_navigation.py:open_component_source"
```

Set the context field the editor follows, then publish `Reveal` so a collapsed slot pops open. `haybale_studio.editors.error_navigation` collects these helpers — prefer calling one over re-implementing the pair at each call site.

When the publisher cannot name the editor, the pairing moves into the editor instead: publish a `RevealSignal` subclass and let the editor's `@reveal_on` hook set the context field, with the framework doing the reveal. Same two steps, same order, declared once on the editor rather than repeated at every call site.

### Hot-reload dependency rule

When your library defines a `Signal` subclass that **another** library subscribes to, declare your library in the subscriber's `LibraryIdentity.dependencies`:

```python
# In the subscriber library's identity:
LIBRARY = LibraryIdentity(
    id="haybale_studio",
    label="Studio",
    # linked_libraries = ["haybale_haystack"] in haybale.toml —
    # we subscribe to its signals, so hot-reload must track it
    # ...
)
```

Without this, hot-reload of the signal-declaring library can leave the subscriber holding a stale class reference, causing `isinstance` checks to spuriously return `False`. Synthetic signals from `signal_field` follow the same rule: if you `@redraw_on(OtherLibState.some_field)`, declare `OtherLibState`'s library in your dependencies.

## Subscribing — uniform across both paths

The decorators don't care which authoring path produced the signal:

```python
from haywire.api.workbench import SessionContext, react_on, redraw_on


class FileViewerEditor(BaseEditor):

    # signal_field signal — the field reference IS the subscription key:
    @redraw_on(SessionContext.active_file)
    def _on_file_changed(self, ctx, signal):
        path = ctx.active_file
        ...

    # Hand-authored signal — the class is the subscription key:
    @redraw_on(SelectionMoved)
    def _on_selection(self, ctx, signal):
        ...   # signal.selected_nodes carries the payload

    # Mix freely:
    @redraw_on(SessionContext.active_file, SelectionMoved)
    def _refresh(self, ctx, signal):
        ...
```

`@redraw_on` triggers `wrapper.redraw()` after the handler returns — exactly once per dispatch pass even if several `@redraw_on` handlers on this editor match the same signal. `@react_on` is for pure side-effects without redraw.

### Inside the handler

**For `signal_field` signals**, the payload is empty. Read the field back:

```python
@redraw_on(SessionContext.active_file)
def _on_file_changed(self, ctx, signal):
    path = ctx.active_file        # current value
    # signal.old / signal.new do NOT exist
```

This matches the framework convention that subscribers always read the source of truth at handler time, not from a cached event payload.

**For hand-authored signals**, the payload is whatever you declared:

```python
@redraw_on(SelectionMoved)
def _on_selection(self, ctx, signal):
    nodes = signal.selected_nodes
    edges = signal.selected_edges
```

### Re-entrant writes

A handler that writes back to a signal field re-enters the dispatch depth-first — the inner emit completes before the outer dispatch resumes.

```python
@react_on(SessionContext.active_file)
def _normalize(self, ctx, signal):
    if ctx.active_file.suffix == ".bak":
        ctx.active_file = ctx.active_file.with_suffix(".txt")  # re-entrant
```

Trivial loops (writing back the same value) self-terminate via the identity short-circuit. Cross-field ping-pong is an author bug; the bus does not guard against it.

## Common patterns

### "I want to add reactive state to my library"

Use `signal_field` on a `SessionState` or `AppState` subclass:

```python
from haywire.api.workbench import SessionState, signal_field


@state
class MyLibState(SessionState):
    active_device: Optional[DeviceInfo] = signal_field(None)
    selected_channels: set[int] = signal_field(set())
```

Subscribers reference the field directly: `@redraw_on(MyLibState.active_device)`.

### "I want to emit a coarse-grained event with payload"

Author a `Signal` subclass:

```python
@dataclass(frozen=True, kw_only=True)
class CalibrationCompleted(Signal):
    device_id: str
    quality: float
    duration_ms: int


# Somewhere in the calibration worker:
ctx.session.publish(CalibrationCompleted(
    device_id=dev.id,
    quality=0.92,
    duration_ms=1340,
))
```

### "I want to model an imperative"

Use `CommandSignal`:

```python
@dataclass(frozen=True, kw_only=True)
class FlashLed(CommandSignal):
    device_id: str
    duration_ms: int


# Emit from anywhere with a Session reference:
ctx.session.publish(FlashLed(device_id="dev-1", duration_ms=200))
```

A single subscriber (typically a device driver editor) handles it. Convention is one subscriber per `CommandSignal` type, but the bus does not enforce that.

### Adding a keyboard command

A keyboard shortcut is an `EditorCommand`. To give your editor a key, subscribe to a command that declares it — one of the nine above, or your own:

```python
from dataclasses import dataclass
from typing import ClassVar

from haywire.api.workbench import BaseEditor, EditorCommand, editor, react_on


@dataclass(frozen=True, kw_only=True)
class Rotate(EditorCommand):
    command_id: ClassVar[str] = "my_lib.rotate"      # unique app-wide
    label: ClassVar[str] = "Rotate"                  # shown in menus and the Shortcuts editor
    default_keys: ClassVar[tuple[str, ...]] = ("Mod+R",)
    # requires: ClassVar[AccessTier] defaults to AccessTier.EDIT; a read-only command lowers it to VIEW


@editor(label="My Editor")
class MyEditor(BaseEditor):
    @react_on(Rotate)
    def _on_rotate(self, ctx, signal: Rotate) -> None:
        ...   # call the editor's rotate verb
```

- **Subscribing claims the keys.** The keymap is built from the commands each editor class subscribes to; there is no separate registration. The handler runs only for key presses aimed at this editor's binding, from a principal holding `requires`.
- **The editor root needs no work.** Slot tab panels already carry `data-hw-binding`, so a pointer-down anywhere in your editor's slot makes the slot the **active slot** and your editor the **target editor**; the slot's bar lights. Keys typed into a text field, or pressed inside an open dialog or Popup, stay with the page; the one exception is a command with `in_text_fields = True` (`Save`), which also fires from a text field. Before it, the focused `input` or `textarea` gets a bubbling `hw-commit` DOM event, then a blur and refocus, so a pending value commits first — a widget that commits on blur listens for `hw-commit` too.
- **Clashes are reported, not raised.** Two commands claiming one combo in the same editor, a browser-reserved combo (`Mod+W`, `Mod+T`, …), a combo that does not parse (see `normalize_combo`), or a `command_id` declared twice each log a warning to the error ledger; see `build_keymap` in `haywire.ui.keymap` for which one wins.
- **Show the key on the menu row** with `hui.menu_row(..., command=Rotate)` or `hui.icon_action(..., command=Rotate)`; the row's `on_click` still calls the verb itself.
- **No default uses Alt**, and Alt combinations are not guaranteed across keyboard layouts (outside macOS, Ctrl+Alt is AltGr and is matched on the character it types). Only the first `default_keys` entry is displayed.

## Constraints

- **Hosts of `signal_field` must inherit `SignalSource`.** The three concrete bases are `SessionContext`, `SessionState`, `AppState`. A class that uses `signal_field()` without one of those fails at class-definition time with a clear error.

- **Shadowing `signal_field`s in subclasses is forbidden.** A subclass that redeclares a parent's signal field raises `TypeError` at class-definition. If a subclass needs different per-class behavior, model it as two different fields.

- **Don't write `signal_field`s in `__init__`.** Container weakref wiring (the `self.session` / `self._dispatcher` references that `_signal_emit` derefs) is stamped between `cls()` and `on_enable()`. Writes during `__init__` predate the wiring and raise. Write in `on_enable()` or later.

- **Hand-authored signals must be frozen dataclasses with `kw_only=True`.** This matches the framework's signal vocabulary; non-frozen or positional dataclasses won't interoperate cleanly with re-entrant write detection or the synthesis path.

- **Subscribers across libraries require the dependency declaration.** See "Hot-reload dependency rule" above.
