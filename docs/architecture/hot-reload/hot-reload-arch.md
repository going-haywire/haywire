---
status: current
doc_template: system-reference
scope: What happens when a library's file is saved — the file watcher and its batches, how registries reload modules and report lifecycle events, the cascade between registries, and what each kind of component does with a reload (nodes, edges, states, settings, widgets, skins, panels, editors, themes)
see-also:
  - ../library-system/library-system-arch.md
  - ../session-and-state/session-and-state-arch.md
  - ../execution/execution-arch.md
  - ../../reference/glossary.md
---

# Hot Reload — Architecture

**Hot reload** lets an author save a library's file and see the change in the running
studio, with no restart. The [library system](../library-system/library-system-arch.md)
watches the folders each library claimed; when files change, the registries that claimed
them reload the changed modules, register the new classes under their old registry keys,
and report what changed. Hot reload does not know what kind of component reloaded: each
consumer (the node factory, the state container, a slot, a panel) handles the reload of its
own kind. Which libraries are watched is in
[install types](../library-system/library-system-arch.md#install-types).

## Parts

| Part | Responsibility |
|---|---|
| File watcher | One per library. Routes every saved, created, moved or deleted file to the registries whose folder holds it at any depth, and to the library's root for anything outside them. Folders are compared as paths, not as text: `nodes2/` beside `nodes/` is outside `nodes/`. Debounced: files saved within one window go out as one batch, and batches never overlap. A file deleted and created again within one window, as git writes a file it changes, goes out as changed. |
| Class registry | Takes `.py` files. Reloads the changed module after the helper modules it imports, then every module that imports it, and registers the new classes under their keys. A created file whose module is already loaded is reloaded the same way. |
| Document registry | Takes files of its own suffix directly inside a folder it registered (a [`MacroRegistry`](../../reference/api/MacroRegistry.md) `.hwm` in `macros/`, a catalog `.json` in `catalog/`), the files its startup load reads, and parses them again; any other file, such as `docs/index.json`, it ignores. A save that changes no byte notifies nobody. |
| Lifecycle events | What a registry reports per registry key: added, reloaded, removed, or reload failed, delivered as one batch to its subscribers on the thread that reloaded (the file watcher's, for a saved file). The editor registry delivers its batches on the event loop instead, since its subscribers draw; the skin factory and a panel host move theirs there too. |
| Registry cascade | A reload in one registry is passed on to the registries that depend on it: types to adapters, widgets and nodes; settings to states, nodes, skins, panels and editors; states to nodes, panels and editors. |
| `haybale.toml` watcher | Refreshes the library's label, `linked_libraries` and `on_reload` in place when its `haybale.toml` is saved, with no module reload. |

## What each kind does with a reload

| Kind | On a successful reload |
|---|---|
| Node | Every placement in every open graph is rebuilt from the new code through [`init()`](../../reference/api/BaseNode.md#init): its port values, `props` and store are gone, and only its arrangement and its edges stay. A node whose setup changed keeps its previous setup for the user to restore or discard ([ADR 0062](../../adr/0062-a-reload-keeps-the-previous-setup.md)). A node whose definition lives outside its class absorbs the reload instead ([`BaseNode.on_class_reloaded`](../../reference/api/BaseNode.md#on_class_reloaded)): a Macro placement swaps its interior and keeps its values ([ADR 0038](../../adr/0038-a-placements-interior-is-runtime-state.md)). |
| Edge | Rebuilds against the new ports and adapter chains, and unlinks if it no longer passes ([edges](../execution/edges/edges-arch.md)). |
| Adapter | Each edge whose chain holds it builds its chain again. |
| Widget, skin | The cards that use it redraw, on the event loop. |
| State | The old instance is disabled and a new one enabled; what it held is lost ([ADR 0103](../../adr/0103-an-appstate-enables-after-its-batch-and-a-reload-starts-it-afresh.md), [session and state](../session-and-state/session-and-state-arch.md#invariants)). |
| Settings | The schema is registered again under the same keys, and the values in both settings files are read back for them. |
| Panel, editor | The next draw builds it from the new class, and its panel or slot redraws, on the event loop. |
| Theme | All three tiers follow a reload, on the event loop. The page: each open page writes its workbench theme and the studio's node theme again when the class of either reloads. The graph: each open canvas writes its graph's own node theme again when that class reloads. The node: each card on an open canvas whose node has a node theme of its own writes it again when that class reloads, and no other card is written. A reload of any other theme changes nothing. A theme removed stays on the page, canvas or card until another is picked or the page loads. |

A structural change in a running graph stops the run; the graph starts again, assembled
from scratch, under its `autorestart` policy ([execution](../execution/execution-arch.md#invariants)).

## Invariants

- A reload replaces the module in `sys.modules` and keeps every registry key. Code that kept
  a reference to an old class or instance holds a stale one until it looks it up again.
- A reload that fails (a syntax error, an import error, a helper that fails first) restores
  the previous module and classes, and reports *reload failed* on their keys. A node keeps
  its old instance and shows the error on its card.
- A wire type is not a component, so its module reloads as a helper of the modules that
  import it. A library imports a wire type by its module path, which the cascade follows
  ([ADR 0105](../../adr/0105-how-an-edge-carries-a-value-to-a-port.md)).
- A hot reload records no undo step ([ADR 0062](../../adr/0062-a-reload-keeps-the-previous-setup.md)).
- Hot reload is for development. A module's old objects stay in memory while anything holds
  them; a restart is the only full clean-up.

## Links

Decisions: [0038](../../adr/0038-a-placements-interior-is-runtime-state.md),
[0058](../../adr/0058-a-broken-node-keeps-its-data.md),
[0062](../../adr/0062-a-reload-keeps-the-previous-setup.md),
[0105](../../adr/0105-how-an-edge-carries-a-value-to-a-port.md).
API: [`BaseNode.on_class_reloaded`](../../reference/api/BaseNode.md#on_class_reloaded),
[`NodeWrapper`](../../reference/api/NodeWrapper.md),
[`MacroRegistry`](../../reference/api/MacroRegistry.md),
[`StateRegistry`](../../reference/api/StateRegistry.md).
