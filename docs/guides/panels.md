---
status: draft
doc_template: guide
scope: One panel type per section — folder structure, naming convention, and a live code example for each.
see-also:
  - ../components/panels/panel-canon.md
  - ../reference/glossary.md
---

# Panel types — worked examples

The panel authoring API — the [`@panel`](../reference/api/panel.md) decorator, [`BasePanel`](../reference/api/BasePanel.md), `poll()`, `draw()`, Surfaces, `provides` — is documented in [components/panels/panel-canon](../components/panels/panel-canon.md). This guide shows what's distinctive about each **panel type**: where it lives in the folder hierarchy, what suffix it carries, and a minimal live example.

## Folder structure and naming logic

Panels sit under `panels/` in each library. The folder structure is **advisory only** — it helps humans navigate the codebase, but does not affect where panels appear. What's load-bearing is the [`@panel`](../reference/api/panel.md) decorator's `surface=` (and `hosts=`, for a panel that nests further Surfaces of its own), plus the `poll()` method to gate visibility.

Panels follow a three-level naming convention for organization:

```
panels/
  <editor>/          # which editor surface (properties, graph, file_browser)
    <surface>/       # how the panel is triggered (introspect, setting, menu, toolbar)
      <subject>/     # what data it operates on
```

Suffix rules:
- `*Panel` — display panel shown in the PropertiesEditor sidebar (read-only or settings).
- `*MenuPanel` — action panel shown in a context menu (canvas, node, edge, selection, port, file).
- `*ToolbarPanel` — action panel shown in the floating toolbar.

The suffix helps you recognize panel type at a glance, but the **actual placement** depends on the `surface=` you register with [`@panel`](../reference/api/panel.md).


```
panels/
  properties/
    introspect/     ← organize read-only identity, status, runtime info, errors here
    setting/        ← organize editable settings (app, canvas, node user-settings) here

  graph/
    toolbar/        ← organize floating toolbar panels (SelectionToolbar) here
    menu/
      context/      ← organize the canvas right-click menu's panels (GraphContext and its hosted regions) here
      selection/    ← organize right-click node or multi-selection panels (SelectionMenu) here
      node/         ← reserved for future node-scoped panels; currently empty in production
      edge/         ← organize right-click edge panels (EdgeMenu) here
      port/         ← organize right-click pin panels (PinMenu) here
      skin/         ← organize right-click custom menu panels (a library's own Surface, reached via `data-hw-menu-surface-id`) here

  file_browser/
    menu/           ← organize file browser right-click panels (FileMenu) here
```

**Important:** The folder labels above indicate the *Surface* and *context*. The folder location itself does not determine appearance — the [`@panel`](../reference/api/panel.md) decorator's `surface=` parameter and `poll()` method are what actually wire the panel to the right place.

## Properties / introspect panel

Introspect panels register against inspector Surfaces (e.g. `NodeInspector`, `EdgeInspector`) and render read-only identity or state information in the PropertiesEditor.

Source: `barn/haybale-graph-editor/haybale_graph_editor/panels/properties/introspect/node.py`

`NodeInfoPanel` shows the selected node's label, class name, and node ID:

```python
--8<-- "barn/haybale-graph-editor/haybale_graph_editor/panels/properties/introspect/node.py:node_info_panel"
```

from: `NodeInfoPanel` — registry_key: `haybale-graph-editor:panel:NodeInfoPanel`

**Type-specific:** no `provides` on `NodeInspector` — introspect panels are display-only and declare no `actions:` annotation. `poll()` gates on `ctx.data[EditState].active_node`, so the panel appears only while a node is selected. `with layout:` places all rows inside the panel's container.

## Properties / settings panel

Settings panels register against inspector Surfaces for settings scopes ([`CanvasSettingsSurface`](../reference/api/CanvasSettingsSurface.md), [`AppSettingsSurface`](../reference/api/AppSettingsSurface.md), [`BarnsSurface`](../reference/api/BarnsSurface.md) (library-wide settings), [`ExecutionInspectorSurface`](../reference/api/ExecutionInspectorSurface.md), [`DebugSurface`](../reference/api/DebugSurface.md)) and render a schema using [`render_schema()`](../reference/api/render_schema.md) in the PropertiesEditor.

Source: `barn/haybale-studio/haybale_studio/panels/properties/setting/canvas.py`

`CanvasSettingsPanel` renders the entire `CanvasSettings` schema into the panel:

```python
--8<-- "barn/haybale-studio/haybale_studio/panels/properties/setting/canvas.py:canvas_settings_panel"
```

from: `CanvasSettingsPanel` — registry_key: `haybale-studio:panel:CanvasSettingsPanel`

**Type-specific:** no `actions:` annotation, no `poll()` override — settings panels are always visible for their Surface. [`render_schema(SettingsClass, registry)`](../reference/api/render_schema.md) renders every field in the schema as a labelled input widget.

## Graph menu / canvas panel

The canvas right-click menu is a small tree of Surfaces, not one flat panel list — it is the primary example of a **hosting panel** with regions. `GraphContext` (`barn/haybale-graph-editor/haybale_graph_editor/surfaces/graph_context.py`) is the root Surface that `on_canvas_context` opens; `GraphContextPanel` is the sole panel registered on it, and it implements none of `GraphActions` itself — `SessionContextMenuProvider` does. `GraphContextPanel` **pipes**: it calls `self.render_surface(S, ctx)` without an `actions=` argument, so each nested Surface receives `self.actions` (the host `GraphContextPanel` itself received) rather than `GraphContextPanel`.

Source: `barn/haybale-graph-editor/haybale_graph_editor/panels/graph/menu/graph/context.py`

`GraphContextPanel` arranges an icon-shortcut row and a prime area, each its own hosted Surface, into the *same* popup:

```python
--8<-- "barn/haybale-graph-editor/haybale_graph_editor/panels/graph/menu/graph/context.py:graph_context_panel"
```

from: `GraphContextPanel` — registry_key: `haybale-graph-editor:panel:GraphContextPanel`

**Type-specific:** `hosts=(GraphToolBar, GraphContextBody)` declares the two Surfaces this panel may render; calling `self.render_surface()` on anything not listed there is an authoring error (see [panel-canon §3, "Hosting a surface"](../components/panels/panel-canon.md)). `GraphContextPanel` has no `actions:` annotation of its own — it never calls a verb directly, only passes the host along. `CreateNodeMenuPanel`, registered on `GraphContextBody`, is what actually renders the node-creation menu with search; `PastePanel`, registered on `GraphToolBar`, is the paste shortcut icon. Both receive `GraphActions` — `SessionContextMenuProvider` — by the same pipe, two hops down from where it was first injected.

## Graph menu / selection panel (with its disabled form)

Selection menu panels register against `SelectionMenu` and surface when one or more nodes or edges are selected. This surface is also what the floating toolbar's "⋯" hosts, so every panel here defines `draw_disabled()` too: an inapplicable command greys rather than disappearing, since this is the menu a user can right-click into with an empty selection.

Source: `barn/haybale-graph-editor/haybale_graph_editor/panels/graph/menu/selection/selection.py`

`DeleteSelectionMenuPanel` deletes every selected node and edge in one undo step, and renders its own greyed form when nothing is selected:

```python
--8<-- "barn/haybale-graph-editor/haybale_graph_editor/panels/graph/menu/selection/selection.py:delete_selection_menu_panel"
```

from: `DeleteSelectionMenuPanel` — registry_key: `haybale-graph-editor:panel:DeleteSelectionMenuPanel`

**Type-specific:** `poll()` gates on `edit.selected_nodes or edit.selected_edges` — when it is `False`, the host calls `draw_disabled()` instead of skipping the panel, so a fixed-shape command list never reflows or vanishes as the selection changes. `draw_disabled()` renders the same label, greyed and unclickable (`hui.menu_row(..., enabled=False)`) — it must not touch selection state, only render the inapplicable form. The default `draw_disabled()` (inherited, not overridden) is a no-op, so a panel that skips it keeps vanishing exactly as before; only a panel meant to appear in a fixed-shape menu like this one overrides it. `selection_label()` (a helper in the same file) generates a count-aware button label ("Delete 3 Nodes", "Delete Edge", "Delete Selection").

## Graph toolbar panel

Toolbar panels register against `SelectionToolbar` and contribute a single icon button to the floating toolbar that appears over a canvas selection.

Source: `barn/haybale-graph-editor/haybale_graph_editor/panels/graph/toolbar/selection.py`

`LockToolbarPanel` renders a single lock/unlock icon:

```python
--8<-- "barn/haybale-graph-editor/haybale_graph_editor/panels/graph/toolbar/selection.py:lock_toolbar_panel"
```

from: `LockToolbarPanel` — registry_key: `haybale-graph-editor:panel:LockToolbarPanel`

**Type-specific:** `draw()` renders exactly one `hui.icon_action(...)`. The toolbar host owns the `ui.row` container; each panel just drops a single icon button into it. The panel has no label — only the icon and a tooltip, built by hand (rather than `icon_action`'s `tooltip=`) so the click handler has a handle to retext it — `.tooltip()` stacks a second one rather than replacing the first. The handler re-reads state on every click rather than closing over the draw-time value, since the toolbar does not necessarily re-render between clicks.

## Graph toolbar / dropdown panel (content in a dropdown)

The other thing a toolbar icon can host: a *panel*, not a menu. `AppearanceToolbarPanel` hosts `NodeAppearance` in a `hui.dropdown`, which here opens **above** the toolbar, centred on its icon, rather than beside it (`align=` and `direction=` place it — the same panel can hang below, stand above, or centre on its icon), on click rather than hover, and without `auto-close` — a menu's auto-close dismisses on any click inside, so the first click into a field would shut the panel. The rule of thumb is in [design-guide §8.8c](../reference/design-guide.md): commands go in a `hui.flyout`, content goes in a `hui.dropdown`.

Source: `barn/haybale-graph-editor/haybale_graph_editor/panels/graph/toolbar/appearance.py`

```python
--8<-- "barn/haybale-graph-editor/haybale_graph_editor/panels/graph/toolbar/appearance.py:appearance_toolbar_panel"
```

from: `AppearanceToolbarPanel` — registry_key: `haybale-graph-editor:panel:AppearanceToolbarPanel`

**Type-specific:** it declares a `poll()` and a `draw_disabled()` where its toolbar neighbours do not — `SelectionToolbar.poll` is "something is selected", and a form follows the selection rule of ADR 0049: hidden when nodes and edges are selected together, greyed with the reason when the selected nodes cannot be styled together. What lands inside is `NodeAppearancePanel`, which calls `render_form(...)`: for one node, the live `appearance` slice of its own props bag, with the same rows, reset chrome and subscriptions the properties editor renders, sliced rather than copied; for several, a neutral form whose changes go to every selected node. `EdgeStyleToolbarPanel` is the edge counterpart, hosting `EdgeStyle`. Two things a dropdown body must respect: wrap content in `hw-panel` (the `QMenu` portals to `<body>`, outside the toolbar popup, so `.hw-panel`-scoped CSS otherwise misses it), and put the fields in a *panel* on a hosted surface — the emptiness rule counts what `render_panel` drew, so fields rendered straight into the body would grey the icon.

## Graph menu / overflow panel (a hosting panel that is itself nested)

`GraphMorePanel` (also in `panels/graph/menu/graph/context.py`) is the canvas menu's "…" — a panel that both is a leaf on one Surface (`GraphToolBar`) and hosts another (`GraphMoreActions`) itself. It shows the general shape any extension-point overflow takes: a library that wants to add a canvas-menu command with no obvious home renders into `GraphMoreActions` instead of asking the framework to add a new built-in Surface.

```python
--8<-- "barn/haybale-graph-editor/haybale_graph_editor/panels/graph/menu/graph/context.py:graph_more_panel"
```

from: `GraphMorePanel` — registry_key: `haybale-graph-editor:panel:GraphMorePanel`

**Type-specific:** `hui.dropdown("more_horiz", tooltip="More actions", closes=True)` opens the body on click, and its commands close it (`closes=True`, design-guide §8.8c); `self.render_surface(GraphMoreActions, ctx)` renders whatever is registered there inside it, still piping `self.actions` two hops down from the original host. An empty `GraphMoreActions` — no library has extended it yet — greys the "…" icon retroactively rather than opening an empty dropdown; see [panel-canon §3, "What a nested panel may not assume"](../components/panels/panel-canon.md) and `.insights/feedback_nicegui_nested_menu_flyouts.md`.

## Graph menu / pin panel

Pin (port) context-menu panels register against `PinMenu` and surface when the user right-clicks a pin. Reached structurally, not declaratively: the canvas detects a pin from `data-pin-id` (emitted by every skin's rendered pins), so every skin gets this menu and none can suppress it.

Source: `barn/haybale-graph-editor/haybale_graph_editor/panels/graph/menu/port/port.py`

`PortTypeMenuPanel`, a row of the pin menu's "Edit" submenu (`PinEditMenu`), names the pin's data type and opens its source when clicked:

```python
--8<-- "barn/haybale-graph-editor/haybale_graph_editor/panels/graph/menu/port/port.py:port_type_menu_panel"
```

from: `PortTypeMenuPanel` — registry_key: `haybale-graph-editor:panel:PortTypeMenuPanel`

**Type-specific:** `provides = PortActions` on `PinMenu` is a small Protocol (one verb: [`demote_setting`](../reference/api/demote_setting.md)) — the sibling panel `DetachSettingMenuPanel` is the only one that calls it, enabled only on a promoted inlet. It sits behind an "Edit" submenu row (`PinEditMenuPanel`, hosting `PinEditMenu`) alongside `PortWidgetMenuPanel`, mirroring the "Edit" row the selection menu carries over its own subjects (node, skin, theme). These identity panels call no action: they resolve a registry key and publish [`RevealComponentSource`](../reference/api/RevealComponentSource.md), the same ungated navigation the create-node menu performs on right-click. They are deliberately **not** gated on `ctx.developer_mode` — that gate covers the studio's own internals (which panel class drew a row), whereas a pin's type and widget are the user's own graph vocabulary. Each polls false when its key does not resolve, so a row is never dead: a port with no widget, or a dynamically generated type carrying no `class_identity`, simply draws nothing.

**Two traps this menu had to solve**, both silent, both worth knowing before adding a submenu anywhere (see the emptiness contract, `.insights/project_surface_popup_emptiness_contract.md`):

- **The rows inside a submenu must be their own panels.** The leaf counter that decides whether a `hui.submenu_row` greys itself is bumped by `render_panel`, once per panel, and by nothing else — `hui.menu_row` never touches it. Drawing the rows inline leaves the body's count at 0 and `SubmenuRow.__exit__` greys the anchor after the fact: a fully populated flyout that cannot be opened, with nothing in the DOM to explain why.
- **A menu needs at least one leaf, and a submenu host is not one.** A hosting panel is excluded from the popup's leaf count on purpose, and the counter is reset per flyout level, so what a submenu body draws never reaches the popup's own count. `DetachSettingMenuPanel` therefore overrides `draw_disabled` — without that greyed row, an unpromoted pin's menu would count zero leaves, the popup would be deleted, and **no pin menu would open at all**, taking the edge-drag resume with it.

## Skin menu panel (a library's own Surface)

A skin can add its own context menu on any element it renders, by writing `data-hw-menu-surface-id="<your-surface-id>"` on that element and registering a [`Surface`](../reference/api/Surface.md) — with panels against it — under that id. This is **not** how the pin, node, edge, or canvas menus work; those are structural or framework-declared and cannot be redirected this way. See [skin-canon's context-menu section](../components/skins/skin-canon.md) for the attribute contract.

## File browser menu panel

File browser menu panels register against `FileMenu` (from haybale-studio) and surface in the FileBrowser's right-click menu.

Source: `barn/haybale-haystack/haybale_haystack/panels/file_browser/menu/file.py`

`OpenInHaystackMenuPanel` loads a `.haywire` graph file into the Haystack, without opening an editor tab:

```python
--8<-- "barn/haybale-haystack/haybale_haystack/panels/file_browser/menu/file.py:open_in_haystack_menu_panel"
```

from: `OpenInHaystackMenuPanel` — registry_key: `haybale-haystack:panel:OpenInHaystackMenuPanel`

**Type-specific:** `poll()` checks the file extension via `ctx.data[FileBrowserState].right_clicked_file`. The row's handler loads the file through `HaystackState`, read from `ctx.app_data`; it opens no editor. The panel lives in haybale-haystack (not haybale-studio) because it depends on `HaystackState`, which is owned by that library.
