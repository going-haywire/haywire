---
serve: product
status: current
doc_template: canonical-example
scope: Read when a node or library needs settings — NodeSettings, LibrarySettings, setting() / shadow() / watch(), change subscriptions, panel integration
see-also:
  - ../../architecture/settings/settings-arch.md
  - ../nodes/node-canon.md
  - ../states/state-canon.md
  - ../../reference/glossary.md
---

# Setting — Canonical Example

A **setting** is a value the user configures: a node's threshold, a library's server
address. You declare settings as typed fields on a settings bag, and the studio does
the rest: the panel row with its widget, saving, reset, and promotion to a port. A
**node's bag** holds values per node, saved with the graph; a **library's bag** holds
values for the whole library, saved in the settings files. You write one whenever a
user should be able to change how a node or a library behaves. You don't write one for
what the node only remembers ([`store`](../../reference/api/BaseNode.md#store)) or what
it can compute again ([`cache`](../../reference/api/BaseNode.md#cache)).

## The contract

| You write | What it is | Contract |
|---|---|---|
| a node's bag | a class of fields, attached to the node with `bag()` | [`NodeSettings`](../../reference/api/NodeSettings.md), [`bag`](../../reference/api/bag.md) |
| a library's bag | a class registered with the decorator | [`LibrarySettings`](../../reference/api/LibrarySettings.md), [`@settings`](../../reference/api/settings-function.md) |
| a field | its type, default, label, widget, range, promotion | [`setting`](../../reference/api/setting.md), [`Promotable`](../../reference/api/Promotable.md), [`UiState`](../../reference/api/UiState.md) |
| a mirror | a node field that follows a library field until set | [`shadow`](../../reference/api/shadow.md), [`watch`](../../reference/api/watch.md) |
| reactions | code that runs when a field changes | [`subscribe`](../../reference/api/subscribe.md), [`unsubscribe`](../../reference/api/unsubscribe.md) |
| a port from a field | the field shown as an inlet, outlet or config port | [`promote_setting`](../../reference/api/promote_setting.md), [`demote_setting`](../../reference/api/demote_setting.md) |

A field set on a node is saved; one at its default is not, and keeps following its
default. How a value resolves through the default, global, workspace and local tiers:
[settings architecture](../../architecture/settings/settings-arch.md). A field promoted
to a port shares one value with it ([ADR 0014](../../adr/0014-promotion-as-direction.md)).
Related bags with their own pages: [`ProgressSettings`](../../reference/api/ProgressSettings.md)
for a progress bar on the card, [`EdgeSettings`](../../reference/api/EdgeSettings.md)
for the style of a wire type's edges.

## Examples

### A node's settings

```python
--8<-- "barn/haybale-testing/haybale_testing/nodes/testbed/settings_example.py:settings_example_node"
```

from: `SettingsExampleNode` — registry_key: `haybale-testing:node:SettingsExampleNode`

`tests/barn/test_settings_example.py` checks that the fields start at their defaults and
save nothing, that a value set on the node is saved until reset, that `enabled` follows
the library's setting until set on the node, that the worker reads all three, and that a
settings write makes the node run again.

### A library's settings

```python
--8<-- "barn/haybale-testing/haybale_testing/settings/testing.py:testing_settings"
```

from: `TestingSettings` — registry_key: `haybale-testing:setting:TestingSettings`

The node example mirrors its `default_enabled`. A library gives such a bag a panel on
the Barns surface of the Properties editor with
[`render_schema`](../../reference/api/render_schema.md).

## Rules

- **Construct a library's bag after its library has loaded.** In a state, an editor, a
  panel or a node it works; at module or class level it runs at import time and yields
  an instance that reads defaults, persists nothing and is never upgraded, without an
  error. To read another library's settings, depend on that library, so it loads first.
  The bag reads the settings of the studio its process runs: one per process.
- **A field name never starts with `_`.** Field names become saved keys and panel
  labels, and every framework method on a bag is `_`-prefixed, so a class with such a
  field raises. Hide a field from the panel with `ui_state=UiState.HIDDEN`.
- **Attach a bag with `bag()`.** An inner class works at runtime, but a type checker
  then reads its fields as descriptors inside an annotated method, so `value *
  self.scale.factor` fails the type check; [`bag()`](../../reference/api/bag.md) types
  the attribute as the bag instance it is.
- **React with [`subscribe()`](../../reference/api/subscribe.md) in `post_init()`.** It
  hears every writer: the panel, a reset, an edge into the promoted port. A node's
  subscriptions end when the node is removed; anything else that subscribes, an editor
  or a state, calls [`unsubscribe()`](../../reference/api/unsubscribe.md) when it is done.
- **A settings write makes no data node run.** It dirties no port, whoever writes it, the
  widget of a promoted inlet included; only an edge into a promoted inlet does. A data node
  whose worker reads a field subscribes to it and calls
  [`run_again()`](../../reference/api/BaseNode.md#run_again), as the example does;
  otherwise it keeps its last result until one of its inlets changes
  ([node canon](../nodes/node-canon.md#rules)).
- **Seed a node's face with `promote_default=`, never with a promote in `post_init()`.**
  `post_init()` runs on every load, after the saved promotions are restored, so a
  promotion there comes back each time and the user's demotion never sticks.
- **A setting read only at construction is `Promotable.CONFIG`.** A value a wrapped
  library reads once, when its object is built, would ignore an edge until the next
  restart; a config port shows it on the card without inviting one. `Promotable.NONE`
  is for a field no direction fits, such as a display the node writes itself.
- **A `watch()` field is read-only by convention.** It is drawn disabled and promotes
  to an outlet only; code can still write it.
- **`enabled_when` and `visible_when` name a sibling field.** A name that is not a field
  of the same bag logs a warning when the row is built and leaves the field ungated.
  Presentation never guards a write: a disabled or hidden field stays writable from code.
- **A field's `min` and `max` hold on every write.** Not only the widget keeps a number
  field in range: a write outside it, from the panel, a script or an agent, is refused as
  one the field's `validator` rejects. The panel shows the value as invalid, the
  registry raises `ValueError`, and an assignment in code changes nothing. Both bounds are
  inclusive and apply to numbers only, so clearing an `OPTIONAL` field always works. A
  value loaded from a saved graph or a settings file is not checked; it stays until the
  next write.
- **A value that may be absent is `OPTIONAL[T]`.** Give the parameter's real range and
  let `None` mean "leave the default of the wrapped library alone"; a sentinel such as
  `-1` corrupts the range, and whether a field is set locally cannot stand for absence
  ([ADR 0033](../../adr/0033-absence-is-a-type.md)).
- **An enum-backed setting is a `StrEnum` on a `CHOICES` field.** `CHOICES` saves text,
  so adding a member renumbers nothing in saved graphs; give the enum a `coerce()` that
  falls back to a default, since a stale saved string reaches the render path.
- **Keep a callable list of options fast.** It runs when the menu is built and each time
  it opens; put a slow query behind the menu's `refresh`. When the state the options
  come from changes, the node calls [`redraw()`](../../reference/api/NodeWrapper.md#redraw).
- **A value the node works out itself is `store=StoreStrategy.NEVER`.** It is left out
  of the saved graph, and an edit to it marks nothing unsaved and records no undo step.

Declaring the node that holds the bag: [nodes](../nodes/node-canon.md).
