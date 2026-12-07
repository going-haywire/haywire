---
status: current
doc_template: guide
scope: Read when a library publishes or subscribes to signals — signal_field for reactive state, Signal / CommandSignal subclasses for events with a payload, @redraw_on / @react_on, keyboard commands, the hot-reload dependency rule
see-also:
  - ../components/states/state-canon.md
  - ../architecture/studio/studio-arch.md
  - ../architecture/session-and-state/session-and-state-arch.md
---

# Signals — authoring guide

A **signal** is anything that flows on the per-session bus. Editors and panels subscribe; writes trigger handlers. There are two equally first-class ways to author a signal:

1. **[`signal_field`](../reference/api/signal_field.md)** — declare a field on a host class; assignment emits.
2. **Hand-authored [`Signal`](../reference/api/Signal.md) subclass** — declare a class; publish it with [`ctx.session.publish(...)`](../reference/api/SessionContext.md#session).

Both paths produce signals that travel on the same per-session bus, are subscribed via the same [`@redraw_on`](../reference/api/redraw_on.md) / [`@react_on`](../reference/api/react_on.md) decorators, and follow the same hot-reload semantics. Picking between them is about *how the signal is shaped*, not *what it does*.

## Two equal authoring paths

| Aspect            | [`signal_field`](../reference/api/signal_field.md)                                       | Hand-authored [`Signal`](../reference/api/Signal.md) subclass                  |
| ----------------- | ---------------------------------------------------- | ------------------------------------------------ |
| What you author   | A field on a [`SessionContext`](../reference/api/SessionContext.md), [`SessionState`](../reference/api/SessionState.md) or [`AppState`](../reference/api/AppState.md) subclass | A class in your module                           |
| Emit trigger      | Bare attribute assignment (`ctx.active_file = path`) | Explicit `ctx.session.publish(signal)`           |
| Payload           | None — handler reads the field back                  | Whatever fields you declare on the dataclass     |
| Subscription key  | The field reference ([`SessionContext.active_file`](../reference/api/SessionContext.md#active_file))   | The class ([`SelectionMoved`](../reference/api/SelectionMoved.md))                     |
| Cross-session     | Derived from host class scope (AppState broadcasts)  | Set [`cross_session`](../reference/api/Signal.md#cross_session) to `True` |

The decorators, the bus, the dispatch order, and the handler protocol are identical for both. You can mix them freely in one [`@redraw_on(...)`](../reference/api/redraw_on.md).

## When to use which

Use **[`signal_field`](../reference/api/signal_field.md)** when:

- A single value changed and "just look again" is the right semantic.
- You'd otherwise pair a field with a sibling event class that only announces the field changed.
- The host class already exists ([`SessionContext`](../reference/api/SessionContext.md), your [`SessionState`](../reference/api/SessionState.md), your [`AppState`](../reference/api/AppState.md)).

Use a **hand-authored Signal** when:

- The signal carries payload that *isn't a field value* — a delta (which nodes were added and removed), a reason (why something moved), a transient input (which key was pressed).
- The fact is coarse-grained and modeling it as per-field writes would produce signal storms during a multi-step operation ([`LibraryCatalogChanged`](../reference/api/LibraryCatalogChanged.md), [`GraphDataMutated`](../reference/api/GraphDataMutated.md)).
- You're modeling an imperative — "do X" — rather than an observation. Use [`CommandSignal`](../reference/api/CommandSignal.md) for these ([`Reveal`](../reference/api/Reveal.md), [`Close`](../reference/api/Close.md), [`BroadcastClose`](../reference/api/BroadcastClose.md)).

## Path 1: `signal_field`

### Hosts

[`signal_field`](../reference/api/signal_field.md) works on three hosts, and any other raises `TypeError` when the class is defined:

| Host             | Instance cardinality        | Emit cardinality           |
| ---------------- | --------------------------- | -------------------------- |
| [`SessionContext`](../reference/api/SessionContext.md) | one per session             | this session's bus         |
| [`SessionState`](../reference/api/SessionState.md)   | one per session per class   | this session's bus         |
| [`AppState`](../reference/api/AppState.md)       | one, shared across sessions | broadcast to every session |

The base class says where a write goes: a field on an [`AppState`](../reference/api/AppState.md) reaches every session, the way `ctx.app_data[...]` returns the one shared instance. No flag at the field re-states it.

### Declaring

A field is a class attribute with its value's type and [`signal_field(initial)`](../reference/api/signal_field.md): no signal class, no path, no flags. The [state canon's examples](../components/states/state-canon.md#examples) declare one on an [`AppState`](../reference/api/AppState.md) and one on a [`SessionState`](../reference/api/SessionState.md); [`SessionContext`](../reference/api/SessionContext.md)'s own fields (`active_file`, …) are the same kind.

### Reading and writing

Both are bare attribute access, no `.value`: `ctx.active_file` reads, `ctx.active_file = new_path` writes and publishes, and writing back the object already held publishes nothing.

### Accessing state from a session

[`SessionContext`](../reference/api/SessionContext.md) exposes two scope-bound proxies. Reads look the same regardless of host scope:

- [`SessionContext`](../reference/api/SessionContext.md): a flat attribute, `ctx.active_file`.
- [`SessionState`](../reference/api/SessionState.md), this session's: [`ctx.data[MyState].field`](../reference/api/SessionContext.md#data).
- [`AppState`](../reference/api/AppState.md), shared by every session: [`ctx.app_data[MyState].field`](../reference/api/SessionContext.md#app_data).

Writes take the same path. The subscription key is the field on the class (`MyState.field`), the read path goes through the namespace: the key names the field, the namespace its scope.

### Change detection: identity, not equality

A write publishes unless the value is the very object already held (`is`, not `==`). The same object stays silent; a fresh one publishes, even when it compares equal. That holds for every value type, NaN and types whose `==` raises (numpy, pandas, torch) included, and it is what re-binds subscribers after a hot reload: [`SessionContext.active_library`](../reference/api/SessionContext.md#active_library) gets a fresh, equal object for the reloaded library, and its subscribers re-read.

### In-place mutation does not fire

Assignment publishes; changing the held object in place does not. `state.items.add(x)` publishes nothing, `state.items = state.items | {x}` does: build the new value, then assign it ([`signal_field`](../reference/api/signal_field.md)).

## Path 2: Hand-authored `Signal` subclass

### Declaring

Inherit [`Signal`](../reference/api/Signal.md) for observations or [`CommandSignal`](../reference/api/CommandSignal.md) for imperatives, as a frozen dataclass with `kw_only=True`.

An observation carries only what a subscriber cannot look up for itself. [`SelectionMoved`](../reference/api/SelectionMoved.md) deliberately carries **no** payload — subscribers read the current selection off the owning library's [`SessionState`](../reference/api/SessionState.md), so the signal cannot go stale relative to the state it announces:

```python
--8<-- "packages/haywire-core/src/haywire/core/signals/vocabulary.py:selection_moved"
```

An imperative names its target. [`Reveal`](../reference/api/Reveal.md) takes the **editor class**, not a string key — so a typo is a `NameError` at import rather than a silently dropped command, and the studio opens the editor in that editor's default slot:

```python
--8<-- "packages/haywire-core/src/haywire/core/signals/vocabulary.py:reveal"
```

Naming the class means importing it, which a publisher cannot always do: `haywire-core` may never import a barn library. So [`Reveal`](../reference/api/Reveal.md) is one member of a family rooted at [`RevealSignal`](../reference/api/RevealSignal.md), which carries [`binding_id`](../reference/api/RevealSignal.md) and a label and *nothing* about which editor. Subclasses that name no editor ([`RevealComponentSource`](../reference/api/RevealComponentSource.md), [`RevealComponentDocs`](../reference/api/RevealComponentDocs.md), [`RevealSource`](../reference/api/RevealSource.md), [`RevealAddVolume`](../reference/api/RevealAddVolume.md)) are claimed by whichever editor class declares [`@reveal_on`](../reference/api/reveal_on.md) for them — the publisher describes *what* to show, the editor decides that it is the one to show it. See [components/editors](../components/editors/editor-canon.md#the-contract) for the decorator and its hook contract.

[`Signal`](../reference/api/Signal.md) and [`CommandSignal`](../reference/api/CommandSignal.md) both carry the [`cross_session`](../reference/api/Signal.md#cross_session) flag, `False` by default. Set it on a subclass to reach every session:

```python
--8<-- "packages/haywire-core/src/haywire/core/signals/vocabulary.py:library_catalog_changed"
```

### Emitting

Publish through the session (`CalibrationCompleted` is declared under *Common patterns*). Write any state the signal announces before publishing it: a subscriber reads the state when the signal arrives.

```python
ctx.session.publish(CalibrationCompleted(device_id=dev.id, quality=0.92, duration_ms=1340))
```

[`ctx.session.publish`](../reference/api/SessionContext.md#session) delivers a local signal to this session's handlers, and a [`cross_session`](../reference/api/Signal.md#cross_session) one to every session, this one included. A browser tab is one kind of endpoint on this fan-out; an agent connected over MCP is another, with no browser and no [`SessionContext`](../reference/api/SessionContext.md) ([session and state](../architecture/session-and-state/session-and-state-arch.md)).

[`CommandSignal`](../reference/api/CommandSignal.md) subclasses travel the same way. The studio shell subscribes to the framework's commands and carries them out ([`Reveal`](../reference/api/Reveal.md) opens the editor in its default slot).

### Before you declare one: the framework vocabulary

Check this list first. It is **not** a catalogue of every signal in a running app — any library may declare its own, and most do. It is the set the framework defines and exports in `haywire.api.workbench`, which every library can rely on being present. Reaching for one of these instead of inventing a near-duplicate is what keeps subscribers from having to listen for two signals that mean the same thing.

**Observations** — "X happened"; fan-out, anyone may subscribe:

| Signal | Means | Cross-session |
| --- | --- | --- |
| [`ActiveGraphMoved`](../reference/api/ActiveGraphMoved.md) | The active graph moved | — |
| [`SelectionMoved`](../reference/api/SelectionMoved.md) | Node/edge selection moved on the canvas | — |
| [`RevealGraphInstance`](../reference/api/RevealGraphInstance.md) | "Is this graph yours? If so, select this node/edge." Every open subscriber self-matches | — |
| [`GraphDataMutated`](../reference/api/GraphDataMutated.md) | Graph contents changed (nodes, edges, props) | ✅ |
| [`GraphUnsavedChanged`](../reference/api/GraphUnsavedChanged.md) | A graph's unsaved state changed and nothing else a panel draws did (a value edit on a saved graph); unsaved markers subscribe to it | ✅ |
| [`LibraryCatalogChanged`](../reference/api/LibraryCatalogChanged.md) | Installed-library set/state changed | ✅ |
| [`ErrorLogged`](../reference/api/ErrorLogged.md) | A new error was recorded in the process-wide ledger | ✅ |
| [`ErrorLedgerChanged`](../reference/api/ErrorLedgerChanged.md) | A ledger entry's triage state changed (seen/deleted) | ✅ |
| [`VolumesChanged`](../reference/api/VolumesChanged.md) | The volumes file changed (a volume added, edited, removed or reset); subscribers re-read [`list_volumes()`](../reference/api/list_volumes.md) | ✅ |

**Imperatives** — "do Y"; conventionally one subscriber (the studio shell):

| Signal | Means | Cross-session |
| --- | --- | --- |
| [`Reveal`](../reference/api/Reveal.md) | Bring a **named** editor to the front in its default slot | — |
| [`RevealComponentSource`](../reference/api/RevealComponentSource.md) | "Show this component's code" — a registry key, no editor named | — |
| [`RevealComponentDocs`](../reference/api/RevealComponentDocs.md) | "Show this component's docs" — same shape, different claimant | — |
| [`RevealSource`](../reference/api/RevealSource.md) | "Open this file" — `binding_id` *is* the path, no editor named | — |
| [`RevealAddVolume`](../reference/api/RevealAddVolume.md) | "Let the user add this volume" — the Volumes editor's Add dialog, filled in; the user adds or cancels | — |
| [`Close`](../reference/api/Close.md) | Close every tab bound to `binding_id`, this session | — |
| [`BroadcastClose`](../reference/api/BroadcastClose.md) | Same, but every session — for facts, not clicks | ✅ |

**Editor commands** — [`EditorCommand`](../reference/api/EditorCommand.md) subclasses: "do Y in the editor bound to `binding_id`". A key press publishes one; only the wrapper of that binding delivers it, and only when the session's principal holds the command's `requires` tier ([ADR 0050](../adr/0050-keyboard-commands-are-editor-addressed-command-signals.md)):

| Signal | `command_id` | Default keys | Access |
| --- | --- | --- | --- |
| [`Copy`](../reference/api/Copy.md) | `copy` | `Mod+C` | view |
| [`Cut`](../reference/api/Cut.md) | `cut` | `Mod+X` | edit |
| [`Paste`](../reference/api/Paste.md) | `paste` | `Mod+V` (from the browser's `paste` event; carries `text`) | edit |
| [`Duplicate`](../reference/api/Duplicate.md) | `duplicate` | `Mod+D` | edit |
| [`Delete`](../reference/api/Delete.md) | `delete` | `Delete`, `Backspace` | edit |
| [`Undo`](../reference/api/Undo.md) | `undo` | `Mod+Z` | edit |
| [`Redo`](../reference/api/Redo.md) | `redo` | `Mod+Shift+Z`, `Mod+Y` | edit |
| [`SelectAll`](../reference/api/SelectAll.md) | `select_all` | `Mod+A` | view |
| [`Save`](../reference/api/Save.md) | `save` | `Mod+S` (also from a focused text field) | edit |

`Mod` is Cmd on macOS and Ctrl elsewhere. A command that does not apply in the target editor does nothing. A key whose command needs a tier the principal lacks does not reach the browser either: the studio shows "‹Label› needs ‹tier› access" instead.

Two pairs look similar and are not interchangeable:

- **[`ErrorLogged`](../reference/api/ErrorLogged.md) vs [`ErrorLedgerChanged`](../reference/api/ErrorLedgerChanged.md)** — the first fires only when a *new* error arrives (so it drives toasts and unseen badges); the second fires on triage mutations. Keying a "new error" indicator off the second makes it flash when the user marks something as read.
- **[`Close`](../reference/api/Close.md) vs [`BroadcastClose`](../reference/api/BroadcastClose.md)** — use [`Close`](../reference/api/Close.md) for a session-local decision (this user dismissed a dialog) and [`BroadcastClose`](../reference/api/BroadcastClose.md) only when the underlying entity is gone for *everyone*.

### Navigating the studio with `Reveal`

The most common [`Reveal`](../reference/api/Reveal.md) use is not "open an editor" on its own — it is **point an editor at something and make sure the user is looking at it**. Those are two steps, and doing only the first is a common bug: the panel updates correctly while collapsed, and the user sees nothing happen.

The studio's helper that points the source viewer at a component:

```python
--8<-- "barn/haybale-studio/haybale_studio/editors/error_navigation.py:open_component_source"
```

It publishes [`RevealComponentSource`](../reference/api/RevealComponentSource.md), a [`RevealSignal`](../reference/api/RevealSignal.md) subclass that names what to show and no editor. The editor that declares [`@reveal_on(RevealComponentSource)`](../reference/api/reveal_on.md) sets the context field it follows, then the framework reveals its slot, so a collapsed slot pops open: both steps, in that order, declared once on the editor. haybale-studio keeps such helpers in one module; call one rather than publishing at each call site.

A publisher that can import the editor class may take both steps itself: set the context field the editor follows, then publish [`Reveal`](../reference/api/Reveal.md).

### Hot-reload dependency rule

When your library subscribes to a [`Signal`](../reference/api/Signal.md) subclass that another library defines, list that library's module in your `haybale.toml`:

```toml
linked_libraries = ["haybale_studio"]
```

Without it, after that library reloads, your handlers stay subscribed to its old signal classes and stop firing (the bus dispatches by exact class). A [`signal_field`](../reference/api/signal_field.md) signal follows the same rule: for [`@redraw_on(OtherLibState.some_field)`](../reference/api/redraw_on.md), list the library that declares `OtherLibState`. Every kind of import: [haybale canon, *Hot reload*](../haybale/haybale-canon.md#hot-reload).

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
        ...   # no payload: read the selection from your state

    # Mix freely:
    @redraw_on(SessionContext.active_file, SelectionMoved)
    def _refresh(self, ctx, signal):
        ...
```

[`@redraw_on`](../reference/api/redraw_on.md) redraws the editor after each handler that returns: several handlers matching one signal redraw it once each. [`@react_on`](../reference/api/react_on.md) is for side effects without a redraw.

### Inside the handler

**For [`signal_field`](../reference/api/signal_field.md) signals**, the payload is empty. Read the field back:

```python
@redraw_on(SessionContext.active_file)
def _on_file_changed(self, ctx, signal):
    path = ctx.active_file        # current value
    # signal.old / signal.new do NOT exist
```

This matches the framework convention that subscribers always read the source of truth at handler time, not from a cached event payload.

**For hand-authored signals**, the payload is whatever you declared (`CalibrationCompleted` below):

```python
@react_on(CalibrationCompleted)
def _on_calibrated(self, ctx, signal):
    quality = signal.quality
```

### Re-entrant writes

A handler that writes back to a signal field re-enters the dispatch depth-first — the inner emit completes before the outer dispatch resumes.

```python
@react_on(SessionContext.active_file)
def _normalize(self, ctx, signal):
    if ctx.active_file.suffix == ".bak":
        ctx.active_file = ctx.active_file.with_suffix(".txt")  # re-entrant
```

Trivial loops (writing back the same value) end, since writing the object already held publishes nothing. Cross-field ping-pong is an author bug; the bus does not guard against it.

## Common patterns

### "I want to add reactive state to my library"

Use [`signal_field`](../reference/api/signal_field.md) on a [`SessionState`](../reference/api/SessionState.md) or [`AppState`](../reference/api/AppState.md) subclass:

```python
from haywire.api.workbench import SessionState, signal_field, state


@state
class MyLibState(SessionState):
    active_device: Optional[DeviceInfo] = signal_field(None)
    selected_channels: set[int] = signal_field(set())
```

Subscribers reference the field directly: [`@redraw_on(MyLibState.active_device)`](../reference/api/redraw_on.md).

### "I want to emit a coarse-grained event with payload"

Author a [`Signal`](../reference/api/Signal.md) subclass:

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

Use [`CommandSignal`](../reference/api/CommandSignal.md):

```python
@dataclass(frozen=True, kw_only=True)
class FlashLed(CommandSignal):
    device_id: str
    duration_ms: int


# Emit from anywhere with a Session reference:
ctx.session.publish(FlashLed(device_id="dev-1", duration_ms=200))
```

A single subscriber (typically a device driver editor) handles it. Convention is one subscriber per [`CommandSignal`](../reference/api/CommandSignal.md) type, but the bus does not enforce that.

### Adding a keyboard command

A keyboard shortcut is an [`EditorCommand`](../reference/api/EditorCommand.md). To give your editor a key, subscribe to a command that declares it with [`@react_on`](../reference/api/react_on.md) — one of the nine above, or your own; the [`EditorCommand`](../reference/api/EditorCommand.md) page declares one (`Rotate`, on `Mod+R`) and subscribes an editor to it, and lists what a command declares.

- **Subscribing claims the keys.** The keymap is built from the commands each editor class subscribes to; there is no separate registration. The handler runs only for key presses aimed at this editor's binding, from a principal holding [`requires`](../reference/api/EditorCommand.md#requires).
- **The editor root needs no work.** A pointer-down anywhere in your editor's slot makes the slot the **active slot** and your editor the **target editor**; the slot's bar lights. Keys typed into a text field, or pressed inside an open dialog or Popup, stay with the page; the one exception is a command with [`in_text_fields`](../reference/api/EditorCommand.md#in_text_fields) set ([`Save`](../reference/api/Save.md)), which also fires from a text field. Before it, the focused `input` or `textarea` gets a bubbling `hw-commit` DOM event, then a blur and refocus, so a pending value commits first — a widget that commits on blur listens for `hw-commit` too.
- **Clashes are reported, not raised.** Two commands claiming one combo in the same editor, a browser-reserved combo (`Mod+W`, `Mod+T`, …), a combo that does not parse, or a `command_id` declared twice each log a warning to the error ledger; which one wins: [`EditorCommand.default_keys`](../reference/api/EditorCommand.md#default_keys).
- **Show the key on the menu row** with [`hui`](../reference/api/hui.md)`.menu_row(..., command=Rotate)` or `hui.icon_action(..., command=Rotate)`; the row's `on_click` still calls the verb itself.
- **No default uses Alt**, and Alt combinations are not guaranteed across keyboard layouts (outside macOS, Ctrl+Alt is AltGr and is matched on the character it types). Only the first `default_keys` entry is displayed.

## Constraints

- **A [`signal_field`](../reference/api/signal_field.md) lives on one of the three hosts**, and is not redeclared in a subclass: either raises `TypeError` when the class is defined. A subclass that needs other behaviour declares a second field.

- **Don't write a [`signal_field`](../reference/api/signal_field.md) in `__init__`.** The framework wires the instance to its session or to every session between construction and `on_enable()`; a write before that raises. Write in `on_enable()` or later.

- **Hand-authored signals are frozen dataclasses with `kw_only=True`**, as [`Signal`](../reference/api/Signal.md) is.

- **Subscribers across libraries list it in `linked_libraries`.** See "Hot-reload dependency rule" above.
