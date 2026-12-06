---
serve: product
status: current
doc_template: canonical-example
scope: Read when adding a panel to a panel-aware editor such as Properties — BasePanel, @panel, actions and surfaces, the poll / draw lifecycle, PanelLayout
see-also:
  - ../editors/editor-canon.md
  - ../states/state-canon.md
  - ../../guides/panels.md
  - ../../architecture/studio/studio-arch.md
  - ../../reference/glossary.md
---

# Panel — Canonical Example

A **panel** is a section another editor draws: a section of a properties tab, a row of a
context menu, a button of a toolbar. Its host decides where it goes; the panel says when
it applies and what it shows, and any number of libraries can add panels to one host.
You write one to add to an editor or a menu that exists. You write an
[editor](../editors/editor-canon.md) instead for a view of your own, or for state that
must outlive a redraw: a form with unsaved input, an undo stack.

## The contract

| You write | What it is | Contract |
|---|---|---|
| the decorator | the surface it appears on, its label and order, who may see it | [`@panel`](../../reference/api/panel.md) |
| the class | one section, built anew for every draw | [`BasePanel`](../../reference/api/BasePanel.md) |
| `poll()` | whether the panel applies now | [`BasePanel.poll`](../../reference/api/BasePanel.md#poll) |
| `draw()` | its content, inside `with layout:` | [`BasePanel.draw`](../../reference/api/BasePanel.md#draw), [`PanelLayout`](../../reference/api/PanelLayout.md), [`hui`](../../reference/api/hui.md) |
| `draw_disabled()` | its look while it does not apply, for a command in a menu | [`BasePanel.draw_disabled`](../../reference/api/BasePanel.md#draw_disabled) |
| nested surfaces | surfaces the panel draws itself: a submenu, a toolbar's region | `hosts=` on [`@panel`](../../reference/api/panel.md), [`BasePanel.render_surface`](../../reference/api/BasePanel.md#render_surface) |
| a surface | a place panels appear, and the verbs its host hands them | [`Surface`](../../reference/api/Surface.md), [`Surface.provides`](../../reference/api/Surface.md#provides) |

A panel names its surface by class, and hosts match it by the surface's `id`
([ADR 0009](../../adr/0009-surface-id-stable-key.md)). The framework's surfaces are
[`AppSettingsSurface`](../../reference/api/AppSettingsSurface.md),
[`CanvasSettingsSurface`](../../reference/api/CanvasSettingsSurface.md),
[`ExecutionInspectorSurface`](../../reference/api/ExecutionInspectorSurface.md),
[`BarnsSurface`](../../reference/api/BarnsSurface.md),
[`DebugSurface`](../../reference/api/DebugSurface.md) and
[`AccountMenuSurface`](../../reference/api/AccountMenuSurface.md); the graph editor's (the
node, edge, pin and selection menus, the graph, node and edge inspectors) are in its
library. Menus, submenus, toolbars and inspector tabs are one rule at different depths
([ADR 0029](../../adr/0029-surface-model.md)); the hosts and their menus, worked through:
[panels](../../guides/panels.md).

## Example

A surface whose host hands its panels the node verbs, and a panel on it:

```python
--8<-- "barn/haybale-testing/haybale_testing/surfaces/node.py:node_menu_surface"
```

```python
--8<-- "barn/haybale-testing/haybale_testing/panels/graph/menu/node/node.py:delete_node_menu_panel"
```

from: `TestDeleteNodeMenuPanel` — registry_key: `haybale-testing:panel:TestDeleteNodeMenuPanel`

The node menu applies while a node is selected, and its host provides `TestNodeActions`.
The panel annotates `actions` with that protocol for the type-checker, and calls the verb
from its menu row. `tests/ui/panel/test_delete_node_panel_example.py` draws the menu as a
host does and checks that the panel shows only for a selected node, and that clicking its
row deletes that node through the host.

## Rules

- **Keep nothing on the panel.** The host builds a new instance for every draw. UI state
  that must survive a redraw, a folded section, goes in
  [`layout.state_bag`](../../reference/api/PanelLayout.md#state_bag) under a key
  prefixed with your feature (`"expansion:my_section"`); a menu passes none, and forgets
  when it closes.
- **Keep `poll()` cheap.** It runs before every draw of its host. A `poll()` that raises
  counts as `False`.
- **`draw()` may assume `poll()` returned `True`; `draw_disabled()` must not read what
  `poll()` checked.** It runs exactly when that state is missing. Override it in a menu,
  where a command that does not apply greys instead of vanishing
  (`hui.menu_row(..., enabled=False)`).
- **A panel denied by `requires=` draws neither.** A greyed row would advertise a command
  the principal may not use. A panel that does not declare is hidden below `edit`
  ([ADR 0027](../../adr/0027-studio-authentication.md)).
- **Draw only the surfaces named in `hosts=`.** The registry reads `hosts=` to collect the
  redraw signals of nested panels without drawing anything; `render_surface` refuses an
  undeclared surface with an inline error.
- **Pass the host on; it is never guessed.** `render_surface(S, ctx)` hands the nested
  panels the host this panel received. Pass `actions=self` when the panel implements the
  surface's verbs itself, or the object that does.
- **`redraw_on=` works in a persistent host only.** The properties editor subscribes to
  the signals its panels list. A context menu is built each time it opens and subscribes
  to none, so a panel in one reads the current state in `draw()`.
- **Draw with `hui`.** Inside `with layout:`, call [`hui`](../../reference/api/hui.md); on
  a menu every command is `hui.menu_row` or `hui.submenu_row`, never `hui.button`
  ([design guide](../../reference/design-guide.md), §8).
- **`order=` sorts panels within a surface.** On a menu surface that draws bands, panels
  a hundred apart (`order // 100`) get a separator between them. Prefix your own helper
  methods with `hb_`.

Reading library state in `poll()` and `draw()`: [states](../states/state-canon.md).
