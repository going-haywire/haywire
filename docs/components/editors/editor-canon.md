---
serve: product
status: current
doc_template: canonical-example
scope: Read when adding an editor (a slot of the studio's workspace) — BaseEditor, @editor, the draw lifecycle, @redraw_on / @react_on handlers, @reveal_on, reveal and close commands, tab modes
see-also:
  - ../panels/panel-canon.md
  - ../states/state-canon.md
  - ../../guides/signals.md
  - ../../architecture/studio/studio-arch.md
  - ../../reference/glossary.md
---

# Editor — Canonical Example

An **editor** fills one slot of the studio's workspace: the graph canvas, the file
browser, the properties sidebar, a log. Each session gets its own instance, and an editor
whose tabs open per document gets one per tab. You write one when your library needs a
view of its own, with its own tab or icon in a slot. You don't write one to add a section
to an existing editor or menu, which is a [panel](../panels/panel-canon.md), or to show
one value, which is a [widget](../widgets/widget-canon.md).

## The contract

| You write | What it is | Contract |
|---|---|---|
| the decorator | registers the editor: its slot, how its tabs open, who may see it | [`@editor`](../../reference/api/editor.md), [`SlotName`](../../reference/api/SlotName.md), [`OpenBehavior`](../../reference/api/OpenBehavior.md) |
| the class | one view of the workspace | [`BaseEditor`](../../reference/api/BaseEditor.md) |
| `draw()` | builds the editor into a container the framework clears first | [`BaseEditor.draw`](../../reference/api/BaseEditor.md#draw) |
| handlers | methods that run on a signal: a redraw, or a side effect | [`@redraw_on`](../../reference/api/redraw_on.md), [`@react_on`](../../reference/api/react_on.md) |
| a reveal hook | a classmethod that claims a reveal naming no editor | [`@reveal_on`](../../reference/api/reveal_on.md), [`RevealSignal`](../../reference/api/RevealSignal.md) |
| tab hooks | focus, blur, the tab's look, closing, cleanup | [`on_focus`](../../reference/api/BaseEditor.md#on_focus), [`on_blur`](../../reference/api/BaseEditor.md#on_blur), [`draw_tab`](../../reference/api/BaseEditor.md#draw_tab), [`handle_close_request`](../../reference/api/BaseEditor.md#handle_close_request), [`cleanup`](../../reference/api/BaseEditor.md#cleanup) |
| keyboard commands | a handler for a command claims its keys | [`EditorCommand`](../../reference/api/EditorCommand.md), [ADR 0050](../../adr/0050-keyboard-commands-are-editor-addressed-command-signals.md) |

An editor reads and writes state through its [`SessionContext`](../../reference/api/SessionContext.md):
the session's signal fields ([`active_component`](../../reference/api/SessionContext.md#active_component),
[`active_file`](../../reference/api/SessionContext.md#active_file), …) and library state by
class, [`app_data`](../../reference/api/SessionContext.md#app_data) and
[`data`](../../reference/api/SessionContext.md#data) ([states](../states/state-canon.md)).
It drives other tabs by publishing a command on
[`context.session`](../../reference/api/SessionContext.md#session):
[`Reveal`](../../reference/api/Reveal.md) names the editor to bring forward; a
[`RevealSignal`](../../reference/api/RevealSignal.md) subclass such as
[`RevealComponentDocs`](../../reference/api/RevealComponentDocs.md) or
[`RevealSource`](../../reference/api/RevealSource.md) names none, and the editor that
declares `@reveal_on` for it answers; [`Close`](../../reference/api/Close.md) closes this
session's tabs bound to an id, [`BroadcastClose`](../../reference/api/BroadcastClose.md)
every session's. `self.wrapper` is the editor's handle on its tab
([`EditorWrapper`](../../reference/api/EditorWrapper.md): [`redraw()`](../../reference/api/EditorWrapper.md#redraw),
[`refresh_tab_bar()`](../../reference/api/EditorWrapper.md#refresh_tab_bar), [`label`](../../reference/api/EditorWrapper.md#label)). The slots and the shell around them: [studio](../../architecture/studio/studio-arch.md).

## Example

```python
--8<-- "barn/haybale-studio/haybale_studio/editors/component_docs_editor.py:component_docs_editor"
```

from: `ComponentDocsEditor` — registry_key: `haybale-studio:editor:ComponentDocsEditor`

The Component Detail editor sits in the right-hand icon slot and shows the docs of the
session's `active_component`. Its `@redraw_on` handler is empty: the redraw is the point.
Its `@reveal_on` hook answers [`RevealComponentDocs`](../../reference/api/RevealComponentDocs.md),
which an error card publishes knowing only a registry key: the hook points
`active_component` at the key and returns `True`, the framework reveals the editor, and
`draw()` reads the new key. `tests/studio/test_error_navigation.py` checks the hook and
its registration.

## Rules

- **Build in `draw()`, keep state on the instance.** The container is cleared before
  every draw, so an element kept from one draw is gone in the next. What must outlast a
  redraw (the open panels above) is set in `__init__`.
- **Redraw with `@redraw_on`, act with `@react_on`.** A `@redraw_on` handler may be empty;
  the editor redraws after each one that matches, so two handlers on one signal draw it
  twice: give a signal one `@redraw_on` handler. A handler that raises redraws nothing; its
  error is in the Errors editor. A `@react_on` handler redraws nothing unless it calls
  `self.wrapper.redraw()`. Handlers run on every matching signal, also for a tab in the
  background, so keep them cheap.
- **Change the UI on the event loop only.** `draw()`, the handlers and a hot reload of
  the editor's class reach the editor there, whatever thread the reload came from. Work of
  yours on another thread (a download, a device watch, a registry's lifecycle batch you
  subscribed to, which arrives on the thread that reloaded) hands its UI change to the
  loop first: `core.loop.call_soon_threadsafe(self.wrapper.redraw)`. An element changed
  from another thread races NiceGUI's sending of the page's updates, and the batch is lost.
- **An editor whose tabs open per payload answers reveals with `@reveal_on`.** With none
  of its tabs open it has no instance, so no `@react_on` handler exists to answer. The
  hook decides first and writes second, writes only to `context` (the class is shared by
  every session), and returns `False` for a reveal that is not its own.
- **Publish a reveal that names no editor from code that must not import the editor.**
  Core and other libraries publish `RevealSource`, `RevealComponentSource` and the like;
  with no editor to answer, nothing opens and nothing fails. Prefer a second signal type
  to a field that says which editor should act.
- **Close with `Close`, unless the thing is gone for everyone.** `BroadcastClose` closes
  matching tabs in every session; use it when the entity itself was removed (a graph
  deleted, a library reloaded), not for a choice one user made.
- **A keyboard command reaches only the tab it was aimed at.** A handler for
  [`Copy`](../../reference/api/Copy.md) claims `Mod+C` for the editor class; a press is
  delivered only to the tab the user last clicked in, and only when the session holds
  the command's `requires` tier, so the handler checks neither. Your own command:
  [signals](../../guides/signals.md#adding-a-keyboard-command).
- **Declare who may see it.** An editor that does not declare `requires=` is hidden
  below `edit`; one that only reads, or gates its own actions, declares `view`
  ([ADR 0027](../../adr/0027-studio-authentication.md)).
- **Link the library whose signals you subscribe to.** Its library goes in your
  `linked_libraries` ([haybale](../../haybale/haybale-canon.md#hot-reload)); otherwise,
  after it reloads, your editor still subscribes to its old signal classes.

An editor that hosts other libraries' panels, as the properties editor does:
[panels](../panels/panel-canon.md).
