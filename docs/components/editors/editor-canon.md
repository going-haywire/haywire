---
status: draft
doc_template: canonical-example
scope: Authoring editors — BaseEditor subclass, @editor decorator, draw lifecycle, @redraw_on/@react_on handler decorators, @reveal_on class-level reveal claims, Signal vocabulary, Reveal/RevealSignal/Close/BroadcastClose lifecycle commands, OpenBehavior tab modes
see-also:
  - ../panels/panel-canon.md
  - ../states/state-canon.md
  - ../../guides/signals.md
  - ../../architecture/studio/studio-arch.md
  - ../../reference/glossary.md
---

# Editor — Canonical Example

## 1. What it solves

An **editor** is a self-contained UI module that fills one slot of the studio's workspace layout. As an author, you write a class that inherits from [`BaseEditor`](../../reference/api/BaseEditor.md), decorate it with [`@editor(...)`](../../reference/api/editor.md), implement `draw(context, container)` to build its NiceGUI subtree into a provided container, and optionally decorate handler methods with [`@redraw_on(...)`](../../reference/api/redraw_on.md) (framework redraws the editor after the handler returns) or [`@react_on(...)`](../../reference/api/react_on.md) (pure side-effect, no auto-redraw) to react to signals on the session bus. A third decorator, [`@reveal_on(...)`](../../reference/api/reveal_on.md), is class-level rather than per-instance: it claims a reveal aimed at no particular editor, and works even when the editor has no instance yet.

Editors are the primary extension point for adding workspace UI. Once your library's `register_components()` calls `add_folder_to_registry(..., EditorRegistry)`, the editor is auto-discovered and available in any workspace where its `default_slot` is hostable. The studio binds editor instances to slots lazily, one per session.

The lifecycle is: instance is constructed when its wrapper first occupies a slot → the framework auto-subscribes the editor's decorated handler methods to the session's typed signal bus → the framework calls `draw(context, container)` to build the subtree → every published [`Signal`](../../reference/api/Signal.md) whose type matches a decorated handler invokes that handler; for [`@redraw_on`](../../reference/api/redraw_on.md) handlers the wrapper redraws once after the dispatch pass → `cleanup()` runs when the editor is permanently removed.

The redraw model is *clear-and-redraw*, not incremental. The framework clears the NiceGUI element subtree before each `draw()` call. Editors that need cheaper redraws should keep the panel-mounting work behind a local cache and rebuild only the parts that actually changed; the heavy lifting belongs in panels (which have their own `poll`/`draw` cycle within an editor's container).

## 2. How it fits

```text
@editor(label=..., default_slot=...)    EditorRegistry             AppShell + slot
class MyEditor(BaseEditor):              registers class                instantiates per slot;
    def draw(self, context,              on register_components()       wires bus subscriptions
             container): ...                                             for decorated handlers,
                                                                         calls draw() once,
    @redraw_on(SelectionMoved,                                           then redraws when a
               GraphDataMutated)                                         @redraw_on handler fires.
    def _refresh(self, ctx, signal): ...
```

Editors *host* panels (in panel-aware editors like `PropertiesEditor`) but they don't own panel content — that's [components/panels](../panels/panel-canon.md). Editors don't render themselves into the canvas — that's the studio's job. They render into the NiceGUI `Element` that AppShell hands to `draw()`.

**Boundaries.** What slots are, how the AppShell works, the workspace snapshot system — see [architecture/studio](../../architecture/studio/studio-arch.md). Panels — see [components/panels](../panels/panel-canon.md). Library/session state accessed inside editors (e.g. `EditState` for selection) — see [components/states](../states/state-canon.md). Signal classes ([`Signal`](../../reference/api/Signal.md) base, [`CommandSignal`](../../reference/api/CommandSignal.md) for imperatives) — see `haywire/core/signals/`.

## 3. Important concepts

**The [`@editor`](../../reference/api/editor.md) decorator.** Required on every editor class. Sets `class_identity` (an `EditorIdentity` dataclass) and `class_library` (derived from the module). Computes `registry_key` as `<library_id>:editor:<registry_id>`.

| Parameter | Required | Default | Purpose |
|---|---|---|---|
| `label` | no | class name | Display name in tabs and tooltips |
| `default_slot` | no | [`SlotName.EDIT`](../../reference/api/SlotName.md#edit) | [`SlotName.ACTION`](../../reference/api/SlotName.md#action) / `CONTEXT` / `EDIT` / `INFO` / `ASIDE` (or their string values `'action'` / `'context'` / `'edit'` / `'info'` / `'aside'`) |
| `icon` | no | `'extension'` | Material Design icon name |
| `opens` | no | `'required'` | `'required'` / `'on_context'` / `'on_payload'` — see below |
| `description` | no | `''` | Tooltip / accessibility text |
| `registry_id` | no | class name | Unique short ID within the library |
| `requires` | no | [`AccessTier.EDIT`](../../reference/api/AccessTier.md#edit) | Access requirement: the minimum [`AccessTier`](../../reference/api/AccessTier.md) a principal's access right must reach to see this editor — see [ADR 0027](../../adr/0027-studio-authentication.md). An editor that does not declare is hidden below `edit`; a read-only editor, or one that gates its own actions, declares `view` |

[`@editor()`](../../reference/api/editor.md) must be invoked with parentheses; the bare [`@editor`](../../reference/api/editor.md) form raises at class-definition time.

**[`OpenBehavior`](../../reference/api/OpenBehavior.md) — how tabs come into being.** Three values:

- **`required`** — the shell guarantees exactly one auto-populated tab at startup. Uncloseable. Use for persistent panels: side editors, the main graph editor.
- **`on_context`** — singleton tab, on-demand. Content mirrors a slice of session context (e.g. `active_library`); a [`Reveal`](../../reference/api/Reveal.md) lifecycle command opens it. Closeable.
- **`on_payload`** — per-binding_id tab, on-demand. The binding_id is both the tab's identity and its content source; N distinct payloads → N distinct tabs. Closeable.

**Slot × opens.** Any `opens` value is permitted on any `default_slot` — choosing a UX-sensible pairing is up to the editor author (icon slots, ACTION / CONTEXT, are typically `required`, but the decorator does not enforce it). The decorator only raises `ValueError` at class-definition time for an unknown `default_slot` or `opens` value.

**`draw(self, context, container)`** is the only abstract method. The framework calls it on first slot assignment and again whenever a [`@redraw_on`](../../reference/api/redraw_on.md) handler fires. Before each call the framework **clears** `container` — your code starts inside an empty NiceGUI element. Use `with container:` (or store children of one of `container`'s descendants) to build into it.

```python
def draw(self, context: SessionContext, container: Element) -> None:
    with container:
        ui.label('My Editor').classes('text-lg p-4')
        self._content = ui.column().classes('gap-2 p-4')
```

Store references to UI elements you'll later mutate as instance attributes — but remember they live only until the next `draw()` call, since the container is cleared between draws.

**[`@redraw_on(*signal_types)`](../../reference/api/redraw_on.md)** decorates a handler method. The framework subscribes the method to each listed [`Signal`](../../reference/api/Signal.md) subclass on the per-session signal bus when the editor is instantiated. After every matching dispatch, the framework calls `wrapper.redraw()` for you — exactly once per dispatch pass even if several [`@redraw_on`](../../reference/api/redraw_on.md) handlers on this editor match the same signal.

```python
@redraw_on(SelectionMoved, ActiveGraphMoved, GraphDataMutated)
def _refresh_on_state_move(self, ctx: SessionContext, signal: Signal) -> None:
    # Empty body is fine — the redraw is the point. Use the body when
    # there's preparatory state to update before draw() re-runs.
    ...
```

Method names are author-chosen; the decorator is the only marker. Multiple [`@redraw_on`](../../reference/api/redraw_on.md) methods per class are allowed; each declares its own signal-type set. Both [`@redraw_on`](../../reference/api/redraw_on.md) and [`@react_on`](../../reference/api/react_on.md) fire regardless of whether the editor's wrapper is the active tab — backgrounded editors stay current (kept alive by Quasar `ui.tab_panels` keep-alive), so on focus they're already drawn correctly. [`BaseEditor`](../../reference/api/BaseEditor.md) has no abstract handler method to override; the decorator is the contract.

**[`@react_on(*signal_types)`](../../reference/api/react_on.md)** is the pure side-effect variant. The framework dispatches the matching signal to the handler but does **not** auto-redraw afterwards. The author is responsible for any explicit `wrapper.redraw()`, `wrapper.force_close()`, or `session.publish(Reveal/Close/...)` calls inside the body.

```python
@react_on(HaystackTeardown)
def _close_stale_tabs(self, ctx: SessionContext, signal: HaystackTeardown) -> None:
    for eid in signal.entry_ids:
        ctx.session.publish(Close(binding_id=eid))
```

Use [`@react_on`](../../reference/api/react_on.md) when something must happen on every signal reaching this editor (including from backgrounded tabs) but doesn't warrant a redraw of *this* editor — for example, issuing lifecycle commands, marking caches stale, or persisting state. If both side-effect and redraw are needed, prefer two methods: one [`@redraw_on`](../../reference/api/redraw_on.md) (empty body, framework redraws) and one [`@react_on`](../../reference/api/react_on.md) (the side effect). Don't trigger redraws from inside a [`@react_on`](../../reference/api/react_on.md) handler unless you know the redraw shouldn't be amortised across the dispatch pass.

Handlers run synchronously on every matching publish; keep them cheap. The heavy lifting belongs in `draw()`, gated by the redraw decision.

**Keyboard shortcuts — subscribing to an [`EditorCommand`](../../reference/api/EditorCommand.md) claims its keys.** An [`EditorCommand`](../../reference/api/EditorCommand.md) ([`Copy`](../../reference/api/Copy.md), [`Paste`](../../reference/api/Paste.md), [`Undo`](../../reference/api/Undo.md), … or your own subclass) is a [`CommandSignal`](../../reference/api/CommandSignal.md) addressed to one editor binding. Subscribing to one with [`@react_on`](../../reference/api/react_on.md) is all an editor does to get its shortcut: the AppShell builds each editor class's keymap from the commands it subscribes to, and the command class carries the keys (`default_keys`).

```python
--8<-- "barn/haybale-graph-editor/haybale_graph_editor/editors/graph_editor.py:editor_command_handlers"
```

from: `GraphEditor` — registry_key: `haybale-graph-editor:editor:GraphEditor`

Each handler calls one of the editor's canvas verbs (`GraphCanvasManager.copy_selection`, …). Copy and Delete build their canvas events with the same builders the right-click menu and selection toolbar use (`copy_selection_event`, `remove_selection_event`); the canvas verbs additionally keep only the selected ids of this canvas's own graph.

The wrapper delivers a command only when its `binding_id` is this tab's `editor_binding_id` and the session's principal holds the command's `requires` tier, so a handler checks neither — with three graph tabs open, `Mod+C` reaches the one the user last clicked in (the **target editor**). The slot marks each tab's root with `data-hw-binding` (the binding id) and `data-hw-editor` (the editor key); nothing else is needed. A command that does not apply is a silent no-op. To make [`Paste`](../../reference/api/Paste.md) land at the pointer, put a `data-hw-pointer-local` element in your editor whose `hwPointerLocal()` returns `[x, y]` in your own coordinates; without one, `Paste.position` is `None`. Only handler subscriptions on the editor class claim keys and are filtered — a panel's `redraw_on=` does neither. See [guides/signals](../../guides/signals.md#adding-a-keyboard-command) for declaring your own command, and [ADR 0050](../../adr/0050-keyboard-commands-are-editor-addressed-command-signals.md) for the design.

**[`@reveal_on(*reveal_signal_types)`](../../reference/api/reveal_on.md)** is the class-level one, and the difference is not stylistic. [`@redraw_on`](../../reference/api/redraw_on.md) / [`@react_on`](../../reference/api/react_on.md) subscribe an **instance**, at instantiation. An `on_payload` editor has no instance until one of its tabs exists — so with no tab open there is no subscriber, and a signal asking it to open a file reaches nobody and silently does nothing. [`@reveal_on`](../../reference/api/reveal_on.md) is read off the **class** by the AppShell, which is always alive, so it fires whether or not an instance exists and the reveal creates the tab.

Decorate a **classmethod** taking `(cls, context, event)` and returning `bool`:

```python
@reveal_on(RevealSource)
@classmethod
def _on_reveal_source(cls, context: SessionContext, event: RevealSource) -> bool:
    if Path(event.binding_id).suffix.lower() not in EDITABLE_EXTS:
        return False                       # not mine — veto
    context.active_file = Path(event.binding_id)
    return True                            # framework reveals this editor
```

The contract:

- **Return `True` to proceed, `False` to veto.** A veto means "not mine". Decide *first* and write second — a hook that writes to `context` and then vetoes leaves half-applied navigation behind.
- **Write only to `context`.** `cls` is shared by every session in the process, so anything stored there leaks across sessions. Writing session state is enough: the revealed tab's `draw()` runs *after* the hook and reads it, and an already-open tab picks it up through its own [`@redraw_on`](../../reference/api/redraw_on.md) — the same path any other context change takes.
- **`binding_id` / `label` come off the signal**, so the hook never computes them. The slot uses `binding_id` to find-or-add the tab.
- **The hook cannot target one particular open tab** — there is no instance, and `cls` is shared. Use `binding_id` for that, or add an instance-level [`@react_on`](../../reference/api/react_on.md) alongside for work a specific tab must do.

Only [`RevealSignal`](../../reference/api/RevealSignal.md) subclasses are accepted; anything else raises `TypeError` at decoration time (i.e. at import), because a signal with no `binding_id`/`label` cannot describe a reveal. Several editor classes may declare the same signal — each is offered it and decides for itself, so a signal can be routed by content rather than by a discriminator field.

**`on_focus(self, context)`** is called when the editor's wrapper becomes the active tab in its slot — on initial render, on programmatic `Slot.switch_to`, on user tab-click, or via `Slot.add_binding(activate=True)`. **Not** called when the user re-clicks the already-active tab. Runs **before** `draw()` on the newly-activated wrapper, so any context mutations this hook performs are visible to that draw and to any signals the hook broadcasts. Default is a no-op. Editors that own a slice of session state (e.g. a graph editor that updates `active_graph` when its tab becomes active) override this. Read `self.wrapper.binding_id` to disambiguate this instance from siblings.

**`on_blur(self, context)`** is the symmetric counterpart to `on_focus`. Called when *another* wrapper becomes active in the same slot — i.e. this editor is about to move to the background. Default is a no-op. Override to tear down transient UI that should not outlive the editor being visible (e.g. floating toolbars, popups). The call happens before the incoming wrapper's `on_focus` and `draw()`, so any cleanup here is invisible to the new active editor.

*`GraphEditor` lives in `haybale-graph-editor` and reads its container from `app_data[GraphAppState]`. To host a graph in `GraphEditor`, your library must (a) implement the `GraphContainer` protocol (structurally — a duck-typed match is sufficient) and (b) register every open container into `GraphAppState`. `haybale-haystack`'s `GraphEntry` is the reference implementation.*

**`cleanup(self)`** runs when the editor is permanently removed (slot reassigned, hot-reload eviction). Release subscriptions, cancel timers, drop UI references. Default is a no-op.

**`draw_tab(self, context, *, orientation) -> None`** lets an editor control the **interior** of its bar representation — the tab in a tabbed slot (main / bottom) or the icon button in an icon slot (left / right). The slot owns the surrounding `ui.tab` shell: its `name` (binding-id routing), the active-state indicator, the click handler, the unsaved-work (dirty) marker, and the close button. This hook fills only the inside, so an override never reproduces that chrome. `orientation` is `'horizontal'` for tabbed slots (the default draws the label — `self.wrapper.label` when set, else `self.class_identity.label`) and `'vertical'` for icon slots (the default draws `self.class_identity.icon` with the label as a hover tooltip). Override for a custom look — a badge, a colored icon, a thumbnail. Do **not** create a `ui.tab` or set its `name`; render directly into the current slot. For a dynamic per-instance label, set `self.wrapper.label` (e.g. from a save-as / rename flow via `self.wrapper.repayload(..., new_label=...)`); the default `draw_tab` reads it.

When a `draw_tab` override reads state that changes *outside* a normal redraw cycle — a live badge count, a status tint — call **`self.wrapper.refresh_tab_bar()`** to repaint the bar interior now (e.g. from a [`@react_on`](../../reference/api/react_on.md) handler). It is the dirtiness-free counterpart to `set_dirty(refresh=True)` (which is *only* for the unsaved-content flag and its `•` glyph): both share one repaint under the hood, but `refresh_tab_bar()` changes no wrapper state. No-op for detached wrappers.

**`async handle_close_request(self) -> bool`** gates tab close. The slot awaits this when the user clicks the X. Return `True` to allow close, `False` to veto. Editors with unsaved state typically pop a save/discard/cancel dialog and `await` the user's choice. Default returns `True` (always allow). Read `self.wrapper.state.is_dirty` if your editor uses the framework's dirty-state tracking.

**Reading and writing context.** [`SessionContext`](../../reference/api/SessionContext.md) carries a small set of signal fields (`active_file`, `active_library`, `active_component`, theme keys) and two namespaces:

- `context.app_data[Cls]` — [`AppState`](../../reference/api/AppState.md) lookups, shared across all sessions.
- `context.data[Cls]` — [`SessionState`](../../reference/api/SessionState.md) lookups, scoped to this session. Selection state lives here. For the graph canvas, that's `EditState` (in `haybale-studio`):

```python
from haybale_graph_editor.states.edit_state import EditState

node = context.data[EditState].active_node           # NodeWrapper or None
```

See [components/states](../states/state-canon.md) for the full state model.

**Driving other slots — lifecycle commands on the signal bus.** To open or focus a tab in another slot, publish a [`Reveal`](../../reference/api/Reveal.md) command on `context.session`:

```python
from haywire.api.workbench import Reveal

context.session.publish(Reveal(
    editor=LibraryDetailEditor,
    binding_id=library_id,    # for opens='on_payload'
))
```

[`Reveal`](../../reference/api/Reveal.md), [`Close`](../../reference/api/Close.md), and [`BroadcastClose`](../../reference/api/BroadcastClose.md) are [`CommandSignal`](../../reference/api/CommandSignal.md) payloads — the imperative half of the signal vocabulary. They travel on the same per-session typed bus as observation signals and are emitted with the same `session.publish(...)` call. The AppShell subscribes to each command type and routes it: [`Reveal`](../../reference/api/Reveal.md) resolves `editor.class_identity.default_slot` and dispatches to that slot; [`Close(binding_id=...)`](../../reference/api/Close.md) closes every tab bound to a `binding_id` across all slots in the issuing session.

**Revealing without naming an editor.** [`Reveal`](../../reference/api/Reveal.md) requires importing the editor class — fine when you own it, impossible from `haywire-core`, which may never import a barn library (see [the dependency direction rule](../../architecture/studio/studio-arch.md)). [`Reveal`](../../reference/api/Reveal.md) is therefore one of a family: [`RevealSignal`](../../reference/api/RevealSignal.md) is the base, carrying `binding_id` and `label` and *nothing* about which editor. [`Reveal`](../../reference/api/Reveal.md) adds `editor`; the other subclasses name none, and are claimed by whichever editor class declares [`@reveal_on`](../../reference/api/reveal_on.md) for them:

```python
from haywire.api.workbench import RevealComponentSource, RevealSource

# "show me this component's code" — a registry key, no editor named.
context.session.publish(RevealComponentSource(registry_key="lib:node:MyNode"))

# "open this file" — binding_id IS the path (a file editor binds tabs by path,
# so a separate `path` field would be the same string twice).
context.session.publish(RevealSource(binding_id=str(path), label=path.name))
```

This is the inversion that lets a core-owned surface — a settings row's Developer menu, say — open an editor that lives in a barn library. Core publishes a key or a path; the library that owns the viewer claims it. With no such library installed nothing answers, which is a working configuration rather than an error (the same fire-and-forget shape as [`RevealGraphInstance`](../../reference/api/RevealGraphInstance.md)).

Prefer a **second signal type** over a discriminator field on one signal. [`RevealComponentSource`](../../reference/api/RevealComponentSource.md) (a component) and [`RevealSource`](../../reference/api/RevealSource.md) (a file) are separate types because each is *fully* handled by whichever editor claims it; folding them into one signal with a `target=` field would force one subscriber to branch and act on another editor's behalf.

Lifecycle commands are **local by default** — session-scoped UI actions like [`Reveal`](../../reference/api/Reveal.md)-on-click belong to the issuing session. Subclasses can opt into cross-peer fan-out by setting `cross_session: ClassVar[bool] = True` (same class-level flag used by [`Signal`](../../reference/api/Signal.md)); `Session.publish(...)` then delegates to `SignalDispatcher.broadcast(...)` so every session's AppShell receives the command. Use this for fact-driven imperatives where the underlying entity is gone for everyone — [`BroadcastClose(binding_id=...)`](../../reference/api/BroadcastClose.md) is the built-in: close matching tabs in **every** session.

```python
from haywire.api.workbench import BroadcastClose

# Underlying entry removed everywhere — close any GraphEditor tab bound
# to it, in this session AND every peer session.
context.session.publish(BroadcastClose(binding_id=entry_id))
```

[`BroadcastClose`](../../reference/api/BroadcastClose.md) is a subclass of [`Close`](../../reference/api/Close.md). Because the bus matches subscribers by exact type, AppShell subscribes separately to [`Close`](../../reference/api/Close.md) and [`BroadcastClose`](../../reference/api/BroadcastClose.md), but the close handler is the same and reads the shared `binding_id` field. Prefer [`Close`](../../reference/api/Close.md) for session-local UI actions; reserve [`BroadcastClose`](../../reference/api/BroadcastClose.md) for cases where the close decision follows from a global fact rather than a session-local interaction.

**Error navigation — using [`Reveal`](../../reference/api/Reveal.md) with error locators.** An error surface (such as an error list or detail viewer) can offer users direct navigation back to what the error was about. The `HaywireException` carries an **error locator** — stable string ids (`registry_key`, `graph_id`, `node_id`, `edge_id`) that survive the exception's lifecycle (hot-reload, graph close, off-thread logging). `haybale_studio.editors.error_navigation` re-resolves these live at click time:

- **"Open component"** → publish [`RevealComponentSource(registry_key=...)`](../../reference/api/RevealComponentSource.md), claimed by the CONTEXT-slot `ComponentSourceEditor` ([`RevealComponentDocs`](../../reference/api/RevealComponentDocs.md) is the same shape for its documentation)
- **"Open in Studio"** → publish [`RevealSource(binding_id=str(path), label=path.name)`](../../reference/api/RevealSource.md), claimed by the MAIN-slot `CodeEditor`
- **"Show in graph"** → publish the session-local [`RevealGraphInstance(graph_id=..., node_id=...)`](../../reference/api/RevealGraphInstance.md); each open `GraphEditor` in this session self-matches against its own live [`BaseGraph.graph_id`](../../reference/api/BaseGraph.md#graph_id), sets `context.data[EditState].active_node`/`active_edge` to the **resolved wrapper** (not the raw id), and reveals itself

Note what the navigation helpers do *not* do: they name no editor and write no session state. Setting `active_component`/`active_file` is the claiming editor's job, inside its [`@reveal_on`](../../reference/api/reveal_on.md) hook, which runs before the reveal. A helper that wrote context *and* revealed a named editor would be a second copy of the editor's claim rule, free to disagree with it — which is exactly what happened before [`@reveal_on`](../../reference/api/reveal_on.md) existed: "Open in Studio" opened any path in the `CodeEditor`, bypassing the extension veto that the [`RevealSource`](../../reference/api/RevealSource.md) route enforces.

All three actions are optional, disabled when the target is gone (library uninstalled, graph closed, node deleted), and degrade to no-op — nothing reports back whether an editor claimed the signal, and the framework never crashes on a stale locator.

**Imports.**

```python
from haywire.api.workbench import BaseEditor, editor
from haywire.api.workbench import OpenBehavior, SlotName   # for code that inspects the enum
from haywire.api.workbench import react_on, redraw_on, reveal_on
from haywire.api.workbench import (
    Signal,
    SelectionMoved, ActiveGraphMoved, GraphDataMutated,   # observations
    Reveal, Close, BroadcastClose,                        # lifecycle commands
    RevealSignal,                                         # base: reveals naming no editor
    RevealComponentSource, RevealComponentDocs, RevealSource, RevealAddVolume,   # …claimed via @reveal_on
    EditorCommand, Copy, Cut, Paste, Duplicate, Delete, Undo, Redo, SelectAll,   # keyboard commands
)
```

**Hot-reload.** [`EditorRegistry`](../../reference/api/EditorRegistry.md) extends `BaseRegistry`. When an editor class is reloaded, the framework evicts cached instances, calls `cleanup()`, drops the bus subscriptions wired for the decorated handlers, and re-instantiates + `draw()` for any visible bindings. Subscribers that hold a reference to the old class object would see `isinstance()` checks fail spuriously after a reload — this is why library authors who declare their own [`Signal`](../../reference/api/Signal.md) subclasses that other libraries subscribe to must list the declaring library in their own `LibraryIdentity.dependencies`.

## 4. One comprehensive example

The studio's `PropertiesEditor` (`barn/haybale-studio/haybale_studio/editors/properties_editor.py:PropertiesEditor`) is the validation case for the panel-driven bus subscription model: it has **no** [`@redraw_on`](../../reference/api/redraw_on.md) / [`@react_on`](../../reference/api/react_on.md) decorators of its own. Instead, on first `draw()` it resolves the panel registry and hands it to a `PanelRedrawCoordinator` (`haywire.ui.panel.redraw_coordinator`), which unions `redraw_on=` across the editor's current root surfaces — walking each surface's `hosts=` tree transitively, via [`PanelRegistry.get_redraw_signals(surface)`](../../reference/api/PanelRegistry.md#get_redraw_signals) — and subscribes the editor's wrapper to that effective set. When any of those signals publishes, the wrapper redraws and the registered panels re-mount with fresh state. The coordinator *also* subscribes to the panel registry's batch lifecycle channel so it can recompute and re-subscribe when the catalog changes (library install / uninstall / panel hot-reload) — the editor itself owns only registry *resolution* (which can fail on a stubbed / non-studio context); once a registry resolves, the coordinator owns every subscription and its own teardown.

**One shared panel query.** There is no display/action fork any more — [`PanelRegistry.get_panels(surface)`](../../reference/api/PanelRegistry.md#get_panels) is the single query, filtered by `surface.id` alone, used by every host including `PropertiesEditor`. Whether a panel needs a host at all is a property of the *Surface* (its `provides`), not of how it's queried. See [components/panels](../panels/panel-canon.md) for the full contract.

This pattern only applies to host editors with third-party panel content. Most editors decorate their own handler methods directly: `HaystackEditor` and `ComponentSourceEditor` each declare [`@redraw_on`](../../reference/api/redraw_on.md) for what they draw and [`@react_on`](../../reference/api/react_on.md) for side effects.

The editor, from its decorator to its teardown:

```python
--8<-- "barn/haybale-studio/haybale_studio/editors/properties_editor.py:properties_editor_wiring"
```

from: `PropertiesEditor` — registry_key: `haybale-studio:editor:PropertiesEditor`

The excerpt ends at `cleanup()`; the SurfaceToolbar and the content area are built further down in the source.

What this example exercises:

| Concept | Where |
|---|---|
| [`@editor(label, icon, default_slot=SlotName.CONTEXT, description, order, requires)`](../../reference/api/editor.md) — implicit `opens='required'` | top of class |
| `class_identity` and `class_library` set automatically by the decorator | (set on the class object) |
| Per-instance state initialised in `__init__`, kept across redraws | `__init__` |
| `draw(context, container)` builds the subtree | `draw` |
| Panel-driven bus subscriptions handed to a `PanelRedrawCoordinator` on first draw, which also re-subscribes when the panel catalog changes | `draw` |
| Resolving a dependency from `context.app`, tolerating a stubbed or non-studio context | the registry lookup |
| Dropping every subscription on removal and before a hot reload | `cleanup` |

For the [`Surface`](../../reference/api/Surface.md) and `Panel` extension points the editor hosts, see [components/panels](../panels/panel-canon.md). For the `EditState` reactive state model, see [components/states](../states/state-canon.md). For the bus and the AppShell that subscribes to lifecycle commands, see [architecture/studio](../../architecture/studio/studio-arch.md).

---

## Quick reference

### Authoring checklist

- [ ] [`@editor(label='...', default_slot=SlotName.…)`](../../reference/api/editor.md) — both have sensible defaults; set them deliberately
- [ ] Choose `opens='required'` / `'on_context'` / `'on_payload'`
- [ ] Choose `requires=`: leave the `edit` default for an editor that writes; declare `view` for one that only reads or gates its own actions
- [ ] Inherit from [`BaseEditor`](../../reference/api/BaseEditor.md); implement `draw(self, context, container)` — required
- [ ] Decorate handler methods with [`@redraw_on(*SignalTypes)`](../../reference/api/redraw_on.md) for signals that warrant a full editor redraw — empty body is fine; the framework redraws once per dispatch pass
- [ ] Decorate handler methods with [`@react_on(*SignalTypes)`](../../reference/api/react_on.md) for pure side effects — no auto-redraw; the body owns any explicit `wrapper.redraw()` / `session.publish(Reveal/Close/...)` calls
- [ ] Optional: [`@react_on(Copy)`](../../reference/api/react_on.md) (or any [`EditorCommand`](../../reference/api/EditorCommand.md)) to claim that command's keyboard shortcut for this editor — the wrapper delivers only presses aimed at this tab, from a principal holding the command's `requires` tier
- [ ] Decorate a **classmethod** with [`@reveal_on(*RevealSignalTypes)`](../../reference/api/reveal_on.md) to claim a reveal aimed at no particular editor — required rather than optional for an `opens='on_payload'` editor, which has no instance (and so no [`@react_on`](../../reference/api/react_on.md) subscriber) until one of its tabs exists
- [ ] Initialise instance state in `__init__`; container/UI refs re-fetched in `draw()`
- [ ] Optional: `on_focus(self, context)` — runs *before* `draw()` on the newly-activated wrapper
- [ ] Optional: `on_blur(self, context)` — runs when another wrapper becomes active in this slot; tear down transient UI (toolbars, popups) here
- [ ] Optional: `cleanup(self)` — release subscriptions / timers (the framework drops decorated-handler subscriptions automatically)
- [ ] Optional: `draw_tab(self, context, *, orientation)` — custom tab/icon interior (default draws label / icon; slot owns dirty marker + close button)
- [ ] Optional: `async handle_close_request(self)` — veto/save dialog before tab close
- [ ] Drive other slots with `context.session.publish(Reveal(editor=..., binding_id=...))`
- [ ] Use [`BroadcastClose(binding_id=...)`](../../reference/api/BroadcastClose.md) instead of [`Close(binding_id=...)`](../../reference/api/Close.md) when the underlying entity is gone for every session, not just yours

### Imports

```python
from haywire.api.workbench import BaseEditor, OpenBehavior, SlotName, editor
from haywire.api.workbench import react_on, redraw_on, reveal_on
from haywire.api.workbench import (
    Signal,
    SelectionMoved, ActiveGraphMoved, GraphDataMutated,
    Reveal, Close, BroadcastClose,
    RevealSignal, RevealComponentSource, RevealComponentDocs, RevealSource,   # editor-agnostic reveals
)
```

### Slot rules

The decorator does not constrain `opens` by slot; every combination below is accepted. The "typical" column is convention only — icon slots (ACTION / CONTEXT) render a bar of icons rather than tabs, so multi-instance `on_payload` editors there are unusual but not rejected.

| `default_slot` | Bar style | Typical `opens` |
| --- | --- | --- |
| [`SlotName.ACTION`](../../reference/api/SlotName.md#action) (left edge) | icon bar | `required` |
| [`SlotName.CONTEXT`](../../reference/api/SlotName.md#context) (right edge) | icon bar | `required` |
| [`SlotName.EDIT`](../../reference/api/SlotName.md#edit) (centre) | tab bar | `required`, `on_context`, `on_payload` |
| [`SlotName.INFO`](../../reference/api/SlotName.md#info) (bottom) | tab bar | `required`, `on_context`, `on_payload` |
| [`SlotName.ASIDE`](../../reference/api/SlotName.md#aside) (between EDIT and CONTEXT; opened from the top bar) | tab bar | `required`, `on_context`, `on_payload` |
