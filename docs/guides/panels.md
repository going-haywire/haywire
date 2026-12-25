---
status: current
doc_template: guide
scope: Read when writing a panel of a given kind (properties, menu, toolbar, dropdown, pin, file) — folder and naming conventions, and one embedded example per kind
see-also:
  - ../components/panels/panel-canon.md
  - ../reference/glossary.md
---

# Panel types — worked examples

The panel contract — [`@panel`](../reference/api/panel.md), [`BasePanel`](../reference/api/BasePanel.md), [`Surface`](../reference/api/Surface.md) — and its rules are in the [panel canon](../components/panels/panel-canon.md). This guide shows what's distinctive about each **panel type**: where it lives in the folder hierarchy, what suffix it carries, and a minimal live example.

## Folder structure and naming logic

Panels sit under `panels/` in each library. The folder structure is **advisory only** — it helps humans navigate the codebase, but does not affect where panels appear. What's load-bearing is the [`@panel`](../reference/api/panel.md) decorator's `surface=` (and `hosts=`, for a panel that nests further Surfaces of its own), plus [`poll()`](../reference/api/BasePanel.md#poll) to gate visibility.

Panels follow a three-level naming convention for organization:

```
panels/
  <editor>/          # which editor surface (properties, graph, file_browser)
    <surface>/       # how the panel is triggered (introspect, setting, menu, toolbar)
      <subject>/     # what data it operates on
```

Suffix rules:
- `*Panel` — display panel shown in the properties editor (read-only or settings).
- `*MenuPanel` — action panel shown in a context menu (canvas, node, edge, selection, port, file).
- `*ToolbarPanel` — action panel shown in the floating toolbar.

The suffix helps you recognize panel type at a glance, but the **actual placement** depends on the `surface=` you register with [`@panel`](../reference/api/panel.md).


```
panels/
  properties/
    introspect/     ← organize read-only identity, status, runtime info, errors here
    setting/        ← organize editable settings (app, canvas, node user-settings) here

  graph/
    toolbar/        ← organize the floating selection toolbar's panels here
    menu/
      context/      ← organize the canvas right-click menu's panels (and its hosted regions) here
      selection/    ← organize right-click node or multi-selection panels here
      node/         ← reserved for node-scoped panels; empty today
      edge/         ← organize right-click edge panels here
      port/         ← organize right-click pin panels here
      skin/         ← organize a skin's own menu panels (a library's own Surface) here

  file_browser/
    menu/           ← organize file browser right-click panels here
```

**Important:** The folder labels above indicate the *Surface* and *context*. The folder location itself does not determine appearance — the [`@panel`](../reference/api/panel.md) decorator's `surface=` and the panel's [`poll()`](../reference/api/BasePanel.md#poll) are what wire it to the right place.

## Properties / introspect panel

Introspect panels register against an inspector Surface of the graph editor (node, edge,
graph) and show read-only identity or state in the properties editor.

Source: `barn/haybale-graph-editor/haybale_graph_editor/panels/properties/introspect/node.py`

```python
--8<-- "barn/haybale-graph-editor/haybale_graph_editor/panels/properties/introspect/node.py:node_info_panel"
```

from: `NodeInfoPanel` — registry_key: `haybale-graph-editor:panel:NodeInfoPanel`

**Type-specific:** the node inspector provides no host, so the panel declares no
`actions:`. Its [`poll()`](../reference/api/BasePanel.md#poll) asks whether a node is selected, so it shows only then.

## Properties / settings panel

Settings panels register against a settings Surface
([`CanvasSettingsSurface`](../reference/api/CanvasSettingsSurface.md),
[`AppSettingsSurface`](../reference/api/AppSettingsSurface.md),
[`BarnsSurface`](../reference/api/BarnsSurface.md) for library-wide settings,
[`ExecutionInspectorSurface`](../reference/api/ExecutionInspectorSurface.md),
[`DebugSurface`](../reference/api/DebugSurface.md)) and draw a settings schema with
[`render_schema()`](../reference/api/render_schema.md).

Source: `barn/haybale-studio/haybale_studio/panels/properties/setting/canvas.py`

```python
--8<-- "barn/haybale-studio/haybale_studio/panels/properties/setting/canvas.py:canvas_settings_panel"
```

from: `CanvasSettingsPanel` — registry_key: `haybale-studio:panel:CanvasSettingsPanel`

**Type-specific:** no `actions:` and no [`poll()`](../reference/api/BasePanel.md#poll): a settings panel shows whenever its
Surface does.

## Graph menu / canvas panel

The canvas right-click menu is a small tree of Surfaces, not one flat list: the primary
example of a **hosting panel**. One panel sits on the menu's root Surface and arranges two
hosted Surfaces in the same popup, a row of shortcut icons and the main area. It
implements none of the menu's verbs; it passes on the host it received.

Source: `barn/haybale-graph-editor/haybale_graph_editor/panels/graph/menu/graph/context.py`

```python
--8<-- "barn/haybale-graph-editor/haybale_graph_editor/panels/graph/menu/graph/context.py:graph_context_panel"
```

from: `GraphContextPanel` — registry_key: `haybale-graph-editor:panel:GraphContextPanel`

**Type-specific:** `hosts=` names the two Surfaces it draws, and
[`render_surface()`](../reference/api/BasePanel.md#render_surface) without `actions=`
pipes the host on, so the panels two levels down (the node-creation menu, the paste
icon) call the canvas menu's verbs. A panel that only arranges never calls a verb.

## Graph menu / selection panel (with its disabled form)

Selection menu panels show when one or more nodes or edges are selected. The floating
toolbar's "⋯" opens the same Surface, and a user can right-click into it with nothing
selected, so each panel here also draws a greyed form.

Source: `barn/haybale-graph-editor/haybale_graph_editor/panels/graph/menu/selection/selection.py`

```python
--8<-- "barn/haybale-graph-editor/haybale_graph_editor/panels/graph/menu/selection/selection.py:delete_selection_menu_panel"
```

from: `DeleteSelectionMenuPanel` — registry_key: `haybale-graph-editor:panel:DeleteSelectionMenuPanel`

**Type-specific:** when [`poll()`](../reference/api/BasePanel.md#poll) is false the host calls
[`draw_disabled()`](../reference/api/BasePanel.md#draw_disabled), which draws the same
row greyed and reads no selection, so the menu keeps its shape as the selection changes.
The panel deletes every selected node and edge in one undo step, and its label counts
them ("Delete 3 Nodes").

## Graph toolbar panel

Toolbar panels add one icon button to the floating toolbar over a canvas selection.

Source: `barn/haybale-graph-editor/haybale_graph_editor/panels/graph/toolbar/selection.py`

```python
--8<-- "barn/haybale-graph-editor/haybale_graph_editor/panels/graph/toolbar/selection.py:lock_toolbar_panel"
```

from: `LockToolbarPanel` — registry_key: `haybale-graph-editor:panel:LockToolbarPanel`

**Type-specific:** [`draw()`](../reference/api/BasePanel.md#draw) draws exactly one icon; the toolbar owns the row. The click
handler reads the state again on every click, since the toolbar is not redrawn between
clicks, and the comments in the example say why its tooltip is built by hand.

## Graph toolbar / dropdown panel (content in a dropdown)

A toolbar icon can also open a *panel* of fields rather than a menu: a
[`hui.dropdown`](../reference/api/hui.md) that opens on click, above or below its icon,
and does not close on a click inside. Commands go in a [`hui.flyout`](../reference/api/hui.md), content in a
[`hui.dropdown`](../reference/api/hui.md) ([design guide §8.8c](../reference/design-guide.md)).

Source: `barn/haybale-graph-editor/haybale_graph_editor/panels/graph/toolbar/appearance.py`

```python
--8<-- "barn/haybale-graph-editor/haybale_graph_editor/panels/graph/toolbar/appearance.py:appearance_toolbar_panel"
```

from: `AppearanceToolbarPanel` — registry_key: `haybale-graph-editor:panel:AppearanceToolbarPanel`

**Type-specific:** unlike its toolbar neighbours it declares [`poll()`](../reference/api/BasePanel.md#poll) and
[`draw_disabled()`](../reference/api/BasePanel.md#draw_disabled): a form follows the selection rule of
[ADR 0049](../adr/0049-selection-forms-and-verbs.md), hidden when nodes and
edges are selected together and greyed with the reason when the nodes cannot be styled
together. The fields are a panel on a hosted Surface, not drawn into the dropdown
directly: only panels count as a dropdown's content, and a dropdown with none greys its
icon. The dropdown's contract, including the class its body needs, is the docstring of
[`hui.dropdown`](../reference/api/hui.md).

## Graph menu / overflow panel (a hosting panel that is itself nested)

The canvas menu's "…" is a panel that is a row on one hosted Surface and hosts another
itself. A library that wants a canvas-menu command with no obvious home adds a panel to
that overflow Surface rather than a new built-in one.

```python
--8<-- "barn/haybale-graph-editor/haybale_graph_editor/panels/graph/menu/graph/context.py:graph_more_panel"
```

from: `GraphMorePanel` — registry_key: `haybale-graph-editor:panel:GraphMorePanel`

**Type-specific:** `closes=True` makes the dropdown a menu of commands, each closing it.
The host is piped one level further. While no library adds to the overflow Surface, the
"…" greys instead of opening an empty dropdown
(`.insights/feedback_nicegui_nested_menu_flyouts.md`).

## Graph menu / pin panel

Pin context-menu panels show when the user right-clicks a pin. The canvas finds the pin
from an attribute every skin's rendered pins carry, so every skin gets this menu and none
can suppress it.

Source: `barn/haybale-graph-editor/haybale_graph_editor/panels/graph/menu/port/port.py`

A row of the pin menu's "Edit" submenu names the pin's data type and opens its source:

```python
--8<-- "barn/haybale-graph-editor/haybale_graph_editor/panels/graph/menu/port/port.py:port_type_menu_panel"
```

from: `PortTypeMenuPanel` — registry_key: `haybale-graph-editor:panel:PortTypeMenuPanel`

**Type-specific:** the pin menu's host provides one verb,
[`demote_setting`](../reference/api/demote_setting.md), which only the detach row
calls, enabled on a promoted inlet. The identity rows (type, widget) call no verb: they
publish [`RevealComponentSource`](../reference/api/RevealComponentSource.md), as the
create-node menu does, and are not limited to developer mode, since a pin's type and
widget are the user's own graph vocabulary. Each polls false when its component cannot
be found, so no row is dead.

**Two traps this menu had to solve**, both silent, both worth knowing before you add a
submenu anywhere (the contract: [`BasePanel.render_surface`](../reference/api/BasePanel.md#render_surface);
the history: `.insights/project_surface_popup_emptiness_contract.md`):

- **The rows inside a submenu are panels of their own.** Only a panel counts as a
  submenu's content; a [`hui.menu_row`](../reference/api/hui.md) drawn inline does not, and the submenu row greys
  itself after the fact: a full flyout that cannot be opened, with nothing in the page to
  say why.
- **A menu opens only if a row in it has content.** A hosting panel does not count for
  itself: its submenu row counts once for the menu around it if the submenu's body drew,
  and not at all if it is empty. The detach row therefore draws a greyed form: without it
  an unpromoted pin's menu whose "Edit" submenu has nothing to show would not open at all,
  and the edge drag it interrupted would not resume.

## Skin menu panel (a library's own Surface)

A skin can add its own context menu on any element it renders: it marks the element with
the id of a [`Surface`](../reference/api/Surface.md) it registers, with panels on that
Surface. The pin, node, edge and canvas menus are fixed and cannot be redirected this way.
The attribute: [skin canon, *Rules*](../components/skins/skin-canon.md#rules).

## File browser menu panel

File browser menu panels register against haybale-studio's file menu Surface (`FileMenu`)
and show in the file browser's right-click menu. What can be done with a graph goes on its
graph-file menu (`GraphFileMenu`) instead: the file menu shows it on top for a `.haywire`
file, and the example rows of Component Detail and the Library Detail open it on its own,
without the file's editors. A graph action registers there once and shows in both.

Source: `barn/haybale-haystack/haybale_haystack/panels/file_browser/menu/file.py`

A row on the graph-file menu that loads the graph into the Haystack, without opening an
editor tab:

```python
--8<-- "barn/haybale-haystack/haybale_haystack/panels/file_browser/menu/file.py:open_in_haystack_menu_panel"
```

from: `OpenInHaystackMenuPanel` — registry_key: `haybale-haystack:panel:OpenInHaystackMenuPanel`

**Type-specific:** the surface's `poll()` checks that the file is a graph, so the panel
declares none, and the row loads it through the Haystack's app-wide state. The panel lives
in haybale-haystack, not haybale-studio, because that state is haybale-haystack's.
