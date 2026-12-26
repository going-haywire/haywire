---
status: current
doc_template: system-reference
scope: How settings work under the author surface — settings bags and their kinds (node, graph, edge, library, framework), the registry with its global and workspace tiers, resolution, the one cell per field, mirrors, promotion to ports, the settings files, and what holds across them
see-also:
  - ../../components/settings/setting-canon.md
  - ../hot-reload/hot-reload-arch.md
  - ../session-and-state/session-and-state-arch.md
  - ../../reference/glossary.md
---

# Settings — Architecture

A **setting** is a typed value a user edits and keeps: a node's threshold, a graph's edge
colour, a library's server address, the studio's undo depth. Settings live in **bags**,
classes that declare their fields with [`setting()`](../../reference/api/setting.md). One
value can be claimed at several places (the code's default, the user's global preference,
the project, one node), and the settings system decides which claim wins, saves each claim
where it belongs, and tells every view when a value changes. Runtime data that is not kept
is [state](../session-and-state/session-and-state-arch.md), not a setting. How to declare
one is the [setting canon](../../components/settings/setting-canon.md).

## Parts

| Part | Responsibility |
|---|---|
| [`Settings`](../../reference/api/Settings.md) | The base of every bag. Each field holds its value in one [`DataField`](../../reference/api/DataField.md) cell, the same kind of cell a port holds. |
| [`NodeSettings`](../../reference/api/NodeSettings.md) | A node's bags, one instance per node, saved with the graph. |
| Graph settings bag | A graph's own bag ([`BaseGraph.props`](../../reference/api/BaseGraph.md#props)), saved with the graph; its fields can be the tier a node's field follows ([ADR 0022](../../adr/0022-graph-settings-tier.md)). |
| [`EdgeSettings`](../../reference/api/EdgeSettings.md) | The look a wire type lets the user set per edge, saved with the edge ([ADR 0047](../../adr/0047-edge-settings.md)). |
| [`LibrarySettings`](../../reference/api/LibrarySettings.md) | A library's bag, declared with [`@settings`](../../reference/api/settings-function.md) and registered when the library loads. One value per studio. |
| Framework settings | The framework's own schemas (canvas, execution, undo, debug, …), registered as soon as they are imported. One value per studio. |
| [`SettingsRegistry`](../../reference/api/SettingsRegistry.md) | Holds every library and framework field's definition, the global and workspace tiers, one cell per key, and the subscribers; [`resolve`](../../reference/api/SettingsRegistry.md#resolve) answers which tier won. |
| Settings files | `~/.haywire/settings.json` (the global tier, edited by hand) and `<workspace>/.haywire/settings.json` (the workspace tier, written by the studio, debounced). The studio watches both and reads a file again when it changes. |
| Mirrors | [`shadow()`](../../reference/api/shadow.md) and [`watch()`](../../reference/api/watch.md): a field that follows another setting while it holds no value of its own; a graph mirror follows a field of its graph's bag. |
| Promotion | [`promote_setting`](../../reference/api/promote_setting.md) and [`demote_setting`](../../reference/api/demote_setting.md): a node's field shown as a port as well ([ADR 0014](../../adr/0014-promotion-as-direction.md)). |
| Settings rows | [`render_settings`](../../reference/api/render_settings.md) and [`render_schema`](../../reference/api/render_schema.md) draw a bag in a panel, with the widget each field chose when it was declared ([ADR 0017](../../adr/0017-widget-selection-port-contract.md)). |

## Resolution

Every tier either holds a value or has no opinion, and the highest tier that holds one wins:

1. the field's own value on this bag (a node's, a graph's, an edge's);
2. the workspace tier;
3. the global tier;
4. the default the code declares.

A node field declared to follow its graph's bag reads that bag's field in place of steps 2
and 3. Library and framework fields have no own value: a write goes to the workspace tier,
which the studio saves to the workspace file.

## Invariants

- No tier forces a value; a tier holds one or has no opinion
  ([ADR 0011](../../adr/0011-collapse-settings-tiers.md)).
- A read never walks the tiers. Each field's cell holds the current answer, and whatever
  writes (an edit, a reset, a tier change, a mirror's source, an edge into a promoted
  inlet) brings the cell up to date and notifies once
  ([ADR 0013](../../adr/0013-settings-single-cell.md)). A library or framework field's
  cell is the registry's, one per key, shared by every instance.
- A field holds a value of its own only after a write to it, even one equal to the default;
  a reset drops it, and the field follows the tier below again. An unset mirror follows
  its source; a set one ignores it.
- Every field's type is an [`IType`](../../reference/api/IType.md), refused at class
  definition otherwise, so every value round-trips through its type's dict form in the
  settings files and the graph ([ADR 0012](../../adr/0012-settings-json-persistence.md)).
- The studio never writes the global file. The workspace file sits in the project's
  `.haywire/` folder, which is never committed
  ([ADR 0096](../../adr/0096-a-projects-haywire-folder-is-local.md)).
- A bag saved with a graph keeps only the fields set on it and different from their
  default. A key it no longer declares is skipped on load and dropped at the next save, so
  renaming a field loses its saved value.
- A promoted port and its setting are one cell with two views; the port's id is the
  setting's storage key, and promoting marks nothing set. The promotion is saved in the
  settings block, not with the ports ([ADR 0019](../../adr/0019-settings-owned-promotion.md)),
  and unlinking an inlet shows the setting's own value again
  ([ADR 0105](../../adr/0105-how-an-edge-carries-a-value-to-a-port.md)). A `watch()` field
  promotes to an outlet only.
- Graph and edge bags never promote: they belong to no node.
- Library settings are app-wide: a session state never holds one
  ([session and state](../session-and-state/session-and-state-arch.md#invariants)).
- A library or framework bag built with no registry reads the ambient settings registry
  (`haywire.core.di.context`) when that registry registered its class, and its defaults
  otherwise. A process runs one library system, whose registry is the ambient one: a second
  (`haywire docs`, `haywire verify`, the share flow) runs in a process of its own, since
  building one makes its registry ambient for every bag built after it.
- A hot reload of a schema registers it again under the same keys and reads its values
  back from both files ([hot reload](../hot-reload/hot-reload-arch.md)).

Tests build an isolated registry and bag with the helpers in `haywire.core.di.test_config`;
their docstrings say how.

## Links

Decisions: [0011](../../adr/0011-collapse-settings-tiers.md),
[0012](../../adr/0012-settings-json-persistence.md),
[0013](../../adr/0013-settings-single-cell.md),
[0014](../../adr/0014-promotion-as-direction.md),
[0017](../../adr/0017-widget-selection-port-contract.md),
[0018](../../adr/0018-port-widget-config-serialization-boundary.md),
[0019](../../adr/0019-settings-owned-promotion.md),
[0022](../../adr/0022-graph-settings-tier.md),
[0047](../../adr/0047-edge-settings.md),
[0105](../../adr/0105-how-an-edge-carries-a-value-to-a-port.md).
API: [`Settings`](../../reference/api/Settings.md),
[`setting`](../../reference/api/setting.md),
[`SettingsRegistry`](../../reference/api/SettingsRegistry.md),
[`NodeSettings`](../../reference/api/NodeSettings.md),
[`LibrarySettings`](../../reference/api/LibrarySettings.md),
[`EdgeSettings`](../../reference/api/EdgeSettings.md),
[`shadow`](../../reference/api/shadow.md), [`watch`](../../reference/api/watch.md),
[`promote_setting`](../../reference/api/promote_setting.md),
[`Promotable`](../../reference/api/Promotable.md),
[`render_settings`](../../reference/api/render_settings.md),
[`UiState`](../../reference/api/UiState.md).
