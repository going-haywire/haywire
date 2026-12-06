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

1. **[`signal_field`](../reference/api/signal_field.md)** — declare a field on a host class; assignment emits.
2. **Hand-authored [`Signal`](../reference/api/Signal.md) subclass** — declare a class; emit explicitly via `session.publish(...)`.

Both paths produce signals that travel on the same `SignalBus`, are subscribed via the same [`@redraw_on`](../reference/api/redraw_on.md) / [`@react_on`](../reference/api/react_on.md) decorators, and follow the same hot-reload semantics. Picking between them is about *how the signal is shaped*, not *what it does*.

## Two equal authoring paths

| Aspect            | [`signal_field`](../reference/api/signal_field.md)                                       | Hand-authored [`Signal`](../reference/api/Signal.md) subclass                  |
| ----------------- | ---------------------------------------------------- | ------------------------------------------------ |
| What you author   | A field on a `SignalSource` subclass                 | A class in your module                           |
| Emit trigger      | Bare attribute assignment (`ctx.active_file = path`) | Explicit `session.publish(signal_instance)`      |
| Payload           | None — handler reads the field back                  | Whatever fields you declare on the dataclass     |
| Subscription key  | The field reference ([`SessionContext.active_file`](../reference/api/SessionContext.md#active_file))   | The class ([`SelectionMoved`](../reference/api/SelectionMoved.md))                     |
| Cross-session     | Derived from host class scope (AppState broadcasts)  | Set `cross_session: ClassVar[bool] = True`       |

The decorators, the bus, the dispatch order, and the handler protocol are identical for both. You can mix them freely in one [`@redraw_on(...)`](../reference/api/redraw_on.md).

## When to use which

Use **[`signal_field`](../reference/api/signal_field.md)** when:

- A single value changed and "just look again" is the right semantic.
- You'd otherwise pair a field with a sibling event class that only announces the field changed.
- The host class already exists ([`SessionContext`](../reference/api/SessionContext.md), your [`SessionState`](../reference/api/SessionState.md), your [`AppState`](../reference/api/AppState.md)).

Use a **hand-authored Signal** when:

- The signal carries payload that *isn't a field value* — a delta (which nodes were added and removed), a reason (why something moved), a transient input (which key was pressed).
- The fact is coarse-grained and modeling it as per-field writes would produce signal storms during a multi-step operation (`HaystackReloaded`, [`LibraryCatalogChanged`](../reference/api/LibraryCatalogChanged.md), [`GraphDataMutated`](../reference/api/GraphDataMutated.md)).
- You're modeling an imperative — "do X" — rather than an observation. Use [`CommandSignal`](../reference/api/CommandSignal.md) for these ([`Reveal`](../reference/api/Reveal.md), [`Close`](../reference/api/Close.md), [`BroadcastClose`](../reference/api/BroadcastClose.md)).

## Path 1: `signal_field`

### Hosts

[`signal_field`](../reference/api/signal_field.md) works on the three `SignalSource` subclasses:

| Host             | Instance cardinality        | Emit cardinality           |
| ---------------- | --------------------------- | -------------------------- |
| [`SessionContext`](../reference/api/SessionContext.md) | one per session             | this session's bus         |
| [`SessionState`](../reference/api/SessionState.md)   | one per session per class   | this session's bus         |
| [`AppState`](../reference/api/AppState.md)       | one, shared across sessions | broadcast to every session |

A reader sees `class HaystackState(AppState):` and knows signal fields on it reach every session — the same way they know `ctx.app_data[HaystackState]` returns a shared instance. No flag at the field site re-states this; the base class already does.

### Declaring

```python
from haywire.api.workbench import signal_field

class EditState(SessionState):
    active_node: Optional[NodeWrapper] = signal_field(None)
    selected_nodes: set[str] = signal_field(set())
```

The annotation describes instance-level access — the value, not a wrapper. [`signal_field(initial)`](../reference/api/signal_field.md) takes only the initial value. No signal class, no path argument, no flags.

Identical shape on [`SessionContext`](../reference/api/SessionContext.md):

```python
class SessionContext(SignalSource):
    active_file: Optional[Path] = signal_field(None)
```

And on [`AppState`](../reference/api/AppState.md) — the only difference is emit cardinality (writes broadcast to every session):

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

[`SessionContext`](../reference/api/SessionContext.md) exposes two scope-bound proxies. Reads look the same regardless of host scope:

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

If the short-circuit were `==`-based, this assignment would skip silently. `active_library` on [`SessionContext`](../reference/api/SessionContext.md) is exactly this pattern.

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

Inherit [`Signal`](../reference/api/Signal.md) for observations or [`CommandSignal`](../reference/api/CommandSignal.md) for imperatives. Both are frozen dataclasses with `kw_only=True`:

An observation carries only what a subscriber cannot look up for itself. [`SelectionMoved`](../reference/api/SelectionMoved.md) deliberately carries **no** payload — subscribers read the current selection off the owning library's [`SessionState`](../reference/api/SessionState.md), so the signal cannot go stale relative to the state it announces:

```python
--8<-- "packages/haywire-core/src/haywire/core/signals/vocabulary.py:selection_moved"
```

An imperative names its target. [`Reveal`](../reference/api/Reveal.md) takes the **editor class**, not a string key — so a typo is a `NameError` at import rather than a silently dropped command, and the AppShell can read `class_identity.default_slot` straight off it:

```python
--8<-- "packages/haywire-core/src/haywire/core/signals/vocabulary.py:reveal"
```

Naming the class means importing it, which a publisher cannot always do: `haywire-core` may never import a barn library. So [`Reveal`](../reference/api/Reveal.md) is one member of a family rooted at [`RevealSignal`](../reference/api/RevealSignal.md), which carries `binding_id` and `label` and *nothing* about which editor. Subclasses that name no editor ([`RevealComponentSource`](../reference/api/RevealComponentSource.md), [`RevealComponentDocs`](../reference/api/RevealComponentDocs.md), [`RevealSource`](../reference/api/RevealSource.md), [`RevealAddVolume`](../reference/api/RevealAddVolume.md)) are claimed by whichever editor class declares [`@reveal_on`](../reference/api/reveal_on.md) for them — the publisher describes *what* to show, the editor decides that it is the one to show it. See [components/editors](../components/editors/editor-canon.md#3-important-concepts) for the decorator and its hook contract.

[`Signal`](../reference/api/Signal.md) and [`CommandSignal`](../reference/api/CommandSignal.md) both carry the `cross_session: ClassVar[bool] = False` flag from [`Signal`](../reference/api/Signal.md). Override on a subclass to opt into cross-session broadcast:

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

`publish` / `subscribe` are not `Session`'s own — they come from `SignalPeer`, and a `Session` is one *kind* of peer (the browser-tab kind). Non-browser peers — an agent-facing MCP host, a CLI, a headless embedding — join the same fan-out without a `WorkspaceManager` or a [`SessionContext`](../reference/api/SessionContext.md). Nothing in `haywire.core.signals` imports NiceGUI or knows a browser exists.

[`CommandSignal`](../reference/api/CommandSignal.md) subclasses travel the same way. The AppShell subscribes to each command type and routes it (e.g. [`Reveal`](../reference/api/Reveal.md) opens the editor in its default slot).

### Before you declare one: the framework vocabulary

Check this list first. It is **not** a catalogue of every signal in a running app — any library may declare its own, and most do. It is the set defined by the framework in `haywire.core.signals.vocabulary`, which is the set every library can rely on being present. Reaching for one of these instead of inventing a near-duplicate is what keeps subscribers from having to listen for two signals that mean the same thing.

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

**Imperatives** — "do Y"; conventionally one subscriber (the AppShell):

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

`open_component_source`, in `haybale_studio.editors.error_navigation`, points the source viewer at a component:

```python
--8<-- "barn/haybale-studio/haybale_studio/editors/error_navigation.py:open_component_source"
```

It publishes [`RevealComponentSource`](../reference/api/RevealComponentSource.md), a [`RevealSignal`](../reference/api/RevealSignal.md) subclass that names what to show and no editor. The editor that declares [`@reveal_on(RevealComponentSource)`](../reference/api/reveal_on.md) sets the context field it follows, then the framework reveals its slot, so a collapsed slot pops open: both steps, in that order, declared once on the editor. `haybale_studio.editors.error_navigation` collects these helpers; call one rather than publishing at each call site.

A publisher that can import the editor class may take both steps itself: set the context field the editor follows, then publish [`Reveal`](../reference/api/Reveal.md).

### Hot-reload dependency rule

When your library defines a [`Signal`](../reference/api/Signal.md) subclass that **another** library subscribes to, declare your library in the subscriber's `LibraryIdentity.dependencies`:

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

Without this, hot-reload of the signal-declaring library can leave the subscriber holding a stale class reference, causing `isinstance` checks to spuriously return `False`. Synthetic signals from [`signal_field`](../reference/api/signal_field.md) follow the same rule: if you [`@redraw_on(OtherLibState.some_field)`](../reference/api/redraw_on.md), declare `OtherLibState`'s library in your dependencies.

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

[`@redraw_on`](../reference/api/redraw_on.md) triggers `wrapper.redraw()` after the handler returns — exactly once per dispatch pass even if several [`@redraw_on`](../reference/api/redraw_on.md) handlers on this editor match the same signal. [`@react_on`](../reference/api/react_on.md) is for pure side-effects without redraw.

### Inside the handler

**For [`signal_field`](../reference/api/signal_field.md) signals**, the payload is empty. Read the field back:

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

Use [`signal_field`](../reference/api/signal_field.md) on a [`SessionState`](../reference/api/SessionState.md) or [`AppState`](../reference/api/AppState.md) subclass:

```python
from haywire.api.workbench import SessionState, signal_field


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

A keyboard shortcut is an [`EditorCommand`](../reference/api/EditorCommand.md). To give your editor a key, subscribe to a command that declares it — one of the nine above, or your own:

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
- **The editor root needs no work.** Slot tab panels already carry `data-hw-binding`, so a pointer-down anywhere in your editor's slot makes the slot the **active slot** and your editor the **target editor**; the slot's bar lights. Keys typed into a text field, or pressed inside an open dialog or Popup, stay with the page; the one exception is a command with `in_text_fields = True` ([`Save`](../reference/api/Save.md)), which also fires from a text field. Before it, the focused `input` or `textarea` gets a bubbling `hw-commit` DOM event, then a blur and refocus, so a pending value commits first — a widget that commits on blur listens for `hw-commit` too.
- **Clashes are reported, not raised.** Two commands claiming one combo in the same editor, a browser-reserved combo (`Mod+W`, `Mod+T`, …), a combo that does not parse (see `normalize_combo`), or a `command_id` declared twice each log a warning to the error ledger; see `build_keymap` in `haywire.ui.keymap` for which one wins.
- **Show the key on the menu row** with `hui.menu_row(..., command=Rotate)` or `hui.icon_action(..., command=Rotate)`; the row's `on_click` still calls the verb itself.
- **No default uses Alt**, and Alt combinations are not guaranteed across keyboard layouts (outside macOS, Ctrl+Alt is AltGr and is matched on the character it types). Only the first `default_keys` entry is displayed.

## Constraints

- **Hosts of [`signal_field`](../reference/api/signal_field.md) must inherit `SignalSource`.** The three concrete bases are [`SessionContext`](../reference/api/SessionContext.md), [`SessionState`](../reference/api/SessionState.md), [`AppState`](../reference/api/AppState.md). A class that uses [`signal_field()`](../reference/api/signal_field.md) without one of those fails at class-definition time with a clear error.

- **Shadowing [`signal_field`](../reference/api/signal_field.md)s in subclasses is forbidden.** A subclass that redeclares a parent's signal field raises `TypeError` at class-definition. If a subclass needs different per-class behavior, model it as two different fields.

- **Don't write [`signal_field`](../reference/api/signal_field.md)s in `__init__`.** Container weakref wiring (the `self.session` / `self._dispatcher` references that `_signal_emit` derefs) is stamped between `cls()` and `on_enable()`. Writes during `__init__` predate the wiring and raise. Write in `on_enable()` or later.

- **Hand-authored signals must be frozen dataclasses with `kw_only=True`.** This matches the framework's signal vocabulary; non-frozen or positional dataclasses won't interoperate cleanly with re-entrant write detection or the synthesis path.

- **Subscribers across libraries require the dependency declaration.** See "Hot-reload dependency rule" above.
