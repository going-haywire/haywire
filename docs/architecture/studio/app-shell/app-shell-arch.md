---
status: current
doc_template: system-reference
scope: The page of one studio session — the top and status bars, the five slots and their tabs, where an editor opens and how reveal and close reach it, the workspace layout file, keyboard commands, and what a principal's tier hides
see-also:
  - ../studio-arch.md
  - ../rendering/rendering-arch.md
  - ../../../components/editors/editor-canon.md
  - ../../../reference/design-guide.md
---

# App Shell — Architecture

The **app shell** is the page of one session: a top bar, five slots and a status bar. It
decides where an editor opens and keeps the layout; what an editor shows is the editor's
business. Each session builds its own shell when its page loads, and every slot draws its
editors into the page from there. The visual rules of the layout (sizes, tokens,
retraction) are in the [design guide](../../../reference/design-guide.md#9-layout-anatomy).

## Parts

| Part | Responsibility |
|---|---|
| Top bar | The app name, *Save workspace layout* (edit access), *Check for updates*, the ASIDE toggle, a chip for each signed-in person and each active agent, and the account menu. |
| Status bar | The session's id, a notice when the environment was not synced to the project's pinned version, and the principal and tier when authentication is on. |
| Slots | The five positions of [`SlotName`](../../../reference/api/SlotName.md). ACTION (left) and CONTEXT (right) are icon slots: a bar of icons, one editor shown, the active icon collapses the area. EDIT (centre) and INFO (below it, foldable) are tab slots. ASIDE (between EDIT and CONTEXT) is a tab slot whose whole column leaves the page while closed; it starts closed and 360 px wide ([design guide §9.8](../../../reference/design-guide.md#98-aside-column)) and opens from its top-bar toggle or a reveal. Each slot owns its tabs, the active one and its area. |
| Tabs | A tab of a slot is a binding: an [`EditorWrapper`](../../../reference/api/EditorWrapper.md) for one editor class and, for some editors, a binding id. [`OpenBehavior`](../../../reference/api/OpenBehavior.md) says how many an editor gets: `required` (one, always there, never closed), `on_context` (one, on demand), `on_payload` (one per binding id). |
| Workspace layout | The layout of every slot as JSON, one file per project, `.haywire/workspace_state.json`: its tabs, the active one, whether it is shown and its size. Each slot writes and reads its own part; the file's holder knows nothing of slots. |
| Key listener | In the browser: matches key presses against the session's keymap and tracks the editor under the pointer. The shell turns a match into the [`EditorCommand`](../../../reference/api/EditorCommand.md) the keymap names. |
| Access gate | Blocks input in the page below the session's level mode ([ADR 0060](../../../adr/0060-the-browser-projects-the-route.md)). |

## Invariants

- An editor opens in the `default_slot` its class declares with [`@editor`](../../../reference/api/editor.md). A [`Reveal`](../../../reference/api/Reveal.md),
  or a [`RevealSignal`](../../../reference/api/RevealSignal.md) subclass an editor class claims
  with [`@reveal_on`](../../../reference/api/reveal_on.md), finds or adds the tab there, makes
  it active and opens a collapsed, folded or closed slot. A reveal is dropped with a warning
  when that slot is not on the page, or when an `on_payload` editor gets no binding id.
  The classes a `RevealSignal` is offered to are rebuilt with the keymap: an editor class a
  library installs while the page is open is offered it, one taken out is not, and a
  reloaded class is offered it in place of the old one, without a reload.
- [`Close`](../../../reference/api/Close.md) closes every tab with its binding id in this
  session; [`BroadcastClose`](../../../reference/api/BroadcastClose.md) does so in every
  session, for a thing that is gone for everyone.
- `required` editors come from the registry, never from the layout file: each slot adds
  them when it is built, and adds a new one when a library installs it, without a reload.
- A library taken out takes its editors' tabs with it: when an editor class leaves the
  registry, each slot closes every tab of that editor without a reload, a document's tab
  included, and asks no save-or-discard question as the tab's close button can.
- The layout is one per project and shared by every session; a new page opens with the
  last saved one. Opening, switching, resizing and folding change only this page; the file
  changes when someone with edit access saves the layout ([ADR 0110](../../../adr/0110-one-workspace-layout-per-project-saved-on-purpose.md)). A tab whose editor is no longer
  installed, a `required` editor and a document never saved are not in the file.
- An editor above the principal's tier is neither in a bar nor drawn. When the roster
  changes the principal's tier, the page tells them and reloads.
- A shortcut is a command addressed to one tab: the one the pointer last went down in.
  Only that tab's editor gets it, and only when the principal's tier meets the command's
  requirement; a denied shortcut says which access it needs
  ([ADR 0050](../../../adr/0050-keyboard-commands-are-editor-addressed-command-signals.md)).
  The keymap is rebuilt whenever an editor class is added, removed or reloaded, and the
  `@reveal_on` routing with it.
- The page's workbench theme and the studio's node theme follow a reload of their classes
  without a page load; a reload of any other theme changes nothing on the page.
- A theme pick reaches every open page: each shell writes the picked theme, merged with the
  other one, to its own page, whichever page or thread made the pick, from the event loop the
  page was built on.
- The shell's subscriptions end with its page.

## Links

ADRs: [0004](../../../adr/0004-semantic-slot-names.md) (slot names),
[0050](../../../adr/0050-keyboard-commands-are-editor-addressed-command-signals.md)
(keyboard commands), [0051](../../../adr/0051-operate-tier-and-the-canvas-lock.md) and
[0060](../../../adr/0060-the-browser-projects-the-route.md) (tiers and level modes),
[0083](../../../adr/0083-questionnaires-use-the-surveyjs-format-with-our-own-renderer.md)
(the Questionnaire, ASIDE's first editor),
[0096](../../../adr/0096-a-projects-haywire-folder-is-local.md) (`.haywire/` is local),
[0110](../../../adr/0110-one-workspace-layout-per-project-saved-on-purpose.md) (one layout per project).
API: [`SlotName`](../../../reference/api/SlotName.md),
[`OpenBehavior`](../../../reference/api/OpenBehavior.md),
[`EditorWrapper`](../../../reference/api/EditorWrapper.md),
[`Reveal`](../../../reference/api/Reveal.md),
[`RevealSignal`](../../../reference/api/RevealSignal.md),
[`Close`](../../../reference/api/Close.md),
[`BroadcastClose`](../../../reference/api/BroadcastClose.md),
[`EditorCommand`](../../../reference/api/EditorCommand.md),
[`editor`](../../../reference/api/editor.md). Writing an editor: the
[editor canon](../../../components/editors/editor-canon.md).
