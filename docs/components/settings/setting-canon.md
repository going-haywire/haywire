---
serve: product
status: draft
doc_template: canonical-example
scope: Read when a node or library needs settings — NodeSettings, LibrarySettings, setting() / shadow() / watch(), change subscriptions, panel integration
see-also:
  - ../../architecture/settings/settings-arch.md
  - ../nodes/node-canon.md
  - ../states/state-canon.md
  - ../../reference/glossary.md
---

# Setting — Canonical Example

## 1. What it solves

A **setting** is a configurable value that a user (or a TOML file, or a panel) can change at runtime. As an author, you declare settings in three places depending on scope:

- **NodeSettings** — per-node-instance settings; declared as an inner class on a [`@node`](../../reference/api/node.md) class. Stored in the graph (only when locally overridden), shown in the property panel, accessible via `self.<accessor_name>.<field>` from worker code.
- **LibrarySettings** — library-wide defaults that nodes can mirror; declared as a [`@settings`](../../reference/api/settings-function.md)-decorated class in your library. Backed by `~/.haywire/settings.toml` and `<workspace>/.haywire/settings.toml`.
- **Mirror descriptors** ([`shadow()`](../../reference/api/shadow.md) / [`watch()`](../../reference/api/watch.md)) — a node setting that *references* a global setting. [`shadow()`](../../reference/api/shadow.md) is writable (per-node override allowed); [`watch()`](../../reference/api/watch.md) seeds `ui_state=DISABLED` and `promotable=OUTLET` (renders as a greyed widget, outlet-only-promotable by declaration — writes are not structurally blocked, just conventionally discouraged).

Together these three replace ad-hoc instance attributes, manual TOML parsing, and per-node-config plumbing. One declarative API, automatic panel rendering, hot-reload aware.

The framework-level `FrameworkSettings` class (used for app-internal settings like `ExecutionSettings`, `DebugSettings`) is documented in [architecture/settings](../../architecture/settings/settings-arch.md). Library and node authors only need NodeSettings and LibrarySettings.

## 2. How it fits

```text
Author declares                Framework wires up               Worker reads
────────────────               ──────────────────                ────────────
class filter(NodeSettings):    @node decorator scans inner      self.filter.threshold
   threshold = setting[float]    classes, sets _setting_key,        ↓ resolution chain
   bg = shadow(NodeUI.bg_color)  binds settings instance to        (see architecture)
                                 self.<accessor_name>            → unwrapped value

@settings(namespace='my_lib')  BaseRegistry hot-reload picks    self.api.url, etc.
class MyLibSettings(            up the class; sets cls._registry   - via shadow/watch
   LibrarySettings):                                                from a NodeSettings
   url = setting[str](...)                                        - via direct instantiation
                                                                    from non-node code
```

Every node instance also exposes two more containers, alongside settings:

| Container | Serialized | GUI-visible | Purpose |
|---|---|---|---|
| `self.cache` | No | No | Transient runtime data (lookup tables, buffers, memoization) |
| `self.store` | Yes | No | Persistent internal state users don't see (counters, accumulators) |
| `self.<settings_name>` | Yes (local overrides only) | Yes | Anything users should see and configure |

Use `cache` for "lost on restart, fine"; `store` for "must survive saves, hidden from UI"; settings for "user-facing, configurable, declarative."

**Boundaries.** What a setting *resolves to* (the six-step resolution chain, the SettingsRegistry, three-tier TOML, FrameworkSettings) lives in [architecture/settings](../../architecture/settings/settings-arch.md). Live application/session-lifecycle state owned by editors and panels (the [`@state`](../../reference/api/state.md) decorator) lives in [components/states](../states/state-canon.md). The properties-panel rendering pipeline that reads your settings classes lives in [architecture/studio/canvas](../../architecture/studio/canvas/canvas-arch.md) but the rendering rules below are author-facing.

## 3. Important concepts

**Library-wide settings get a panel.** A [`LibrarySettings`](../../reference/api/LibrarySettings.md) class that users should edit gets a panel on the [`BarnsSurface`](../../reference/api/BarnsSurface.md) surface (`haywire.barn.builtin.surfaces.Barns`, the "Barns" tab right below "Application" in the Properties editor) that calls [`render_schema()`](../../reference/api/render_schema.md) on it; see `ImageSettingsPanel` in `haybale-image`.

**The four Settings classes.** All four inherit from [`Settings`](../../reference/api/Settings.md). Pick by scope:

| Class | Where you declare it | Persisted to | Instances |
|---|---|---|---|
| [`NodeSettings`](../../reference/api/NodeSettings.md) | Inner class on a [`@node`](../../reference/api/node.md) class | Graph file (only overrides) | One per node, owned by the node |
| `GraphSettings` | Framework-internal only (one bag today: `GraphProperties`) | Graph file, under `"props"` (only overrides) | One per graph, owned by the graph (`graph.props`) |
| [`LibrarySettings`](../../reference/api/LibrarySettings.md) | [`@settings`](../../reference/api/settings-function.md)-decorated class in your library | Workspace / global TOML | Construct as many as you need — they share state via the registry |
| `FrameworkSettings` | Framework-internal only | Workspace / global TOML | Construct as many as you need — they share state via the registry |

**Four descriptor types — [`setting()`](../../reference/api/setting.md), [`shadow()`](../../reference/api/shadow.md), [`watch()`](../../reference/api/watch.md), `graph()`.** All four are declared at class level on a Settings subclass:

| Descriptor | Behaviour |
|---|---|
| [`setting[T](default, ...)`](../../reference/api/setting.md) | Local field. Stored in graph (NodeSettings/GraphSettings) or TOML (LibrarySettings/FrameworkSettings). |
| [`shadow(GlobalSettings.field)`](../../reference/api/shadow.md) | Writable mirror of a global (registry-backed) setting. Inherits the source's label/default/type/widget/min/max. Per-node writes are allowed and stored as overrides. Panel shows a `•` prefix and a reset button when locally overridden. |
| [`watch(GlobalSettings.field)`](../../reference/api/watch.md) | Sugar over [`shadow()`](../../reference/api/shadow.md): seeds `ui_state=UiState.DISABLED` (renders as a greyed, non-interactive widget in the panel) and `promotable=Promotable.OUTLET`. Tracks the global value reactively. Writes are still technically legal (no enforced guard) but are a naming/usage convention — a [`watch()`](../../reference/api/watch.md) field is meant to be read, not written. |
| `graph(GraphSettingsField)` | Writable mirror of a field declared on a `GraphSettings` bag (ADR 0022) — the graph-tier analogue of [`shadow()`](../../reference/api/shadow.md). See [§3b](#3b-mirroring-a-graph-setting-from-a-node-bag) below. |

[`shadow()`](../../reference/api/shadow.md) and [`watch()`](../../reference/api/watch.md) accept either a descriptor reference ([`shadow(CanvasSettings.snap_to_grid)`](../../reference/api/shadow.md)) or a raw key string ([`shadow("ui.canvas.snap_to_grid")`](../../reference/api/shadow.md)), and the source must be declared on a DIFFERENT class — a same-bag sibling raises `ValueError`. `graph()` accepts **only** a descriptor reference, and only one whose owner is a `GraphSettings` subclass — `TypeError` at class-definition time otherwise. Use [`shadow()`](../../reference/api/shadow.md)/[`watch()`](../../reference/api/watch.md) for a registry-backed (Framework/Library) source; use `graph()` for a `GraphSettings` source. Pointing [`shadow()`](../../reference/api/shadow.md) at a `GraphSettings` field instead of using `graph()` fails loudly at wiring time (bag construction), naming the fix.

**The accessor name.** A node's `class filter(NodeSettings):` becomes `self.filter` on every instance. The class name is the accessor name — pick descriptive ones (`filter`, `output`, `api`). Multiple accessors per node are allowed; each gets its own `_setting_key` namespace.

**Naming a field: the whole rule is "no leading underscore".** A bag's attribute namespace belongs to your fields — they become graph-JSON keys, TOML keys and panel labels, so they are public identifiers by construction. Every framework operation on a bag is therefore `_`-prefixed (`bag._to_dict()`, `bag._subscribe_field()`, `bag._set_ui_state_all()`, …), and [`Settings`](../../reference/api/Settings.md) carries **no** public names at all. The two namespaces cannot collide, so there is no reserved-word list to memorise or keep up to date.

`Settings.__init_subclass__` enforces it at class-definition time. Before it existed, a field named `to_dict` shadowed the serializer and made saving the graph raise `TypeError` — silent at declaration, fatal much later. To hide a field from the panel use `ui_state=UiState.HIDDEN`, never an underscore.

Only [`setting`](../../reference/api/setting.md) descriptors are policed; helper methods and constants on a bag may be named however you like.

**Iterating a bag's fields — [`settings_fields(bag_or_cls)`](../../reference/api/settings_fields.md).** A module-level function (like [`promote_setting`](../../reference/api/promote_setting.md) / [`demote_setting`](../../reference/api/demote_setting.md)), returning `{field_name: descriptor}` in MRO order. It is the supported spelling; `_settings_descriptors()` is the internal one.

```python
from haywire.api import settings_fields

for name in settings_fields(bag):          # mirror a bag onto a wrapped object
    setattr(target, name, getattr(bag, name))
```

**Sharing one bag across several nodes.** [`@node`](../../reference/api/node.md) collects bags by walking the node's **full MRO, base-first**, so a bag declared on an undecorated shared base is picked up by every decorated subclass. A plain class-body alias works too, and is the lighter option when only some nodes want the bag:

```python
# shared_bags.py
class NmsSettings(NodeSettings):
    enabled = setting[BOOL](True, label="Apply NMS")

# two unrelated nodes, each opting in
@node(...)
class ObjectDetectorNode(BaseEstimatorNode):
    nms = bag(NmsSettings)

@node(...)
class PoseEstimatorNode(BaseEstimatorNode):
    suppression = bag(NmsSettings)     # any accessor name; the same bag twice on one node works too
```

A field is keyed `'<accessor>.<field>'` (its promoted port id and its promotion record). When a shared bag appears under a second accessor name, [`@node`](../../reference/api/node.md) attaches a subclass of it holding its own copies of the fields, so each name keeps its own key.

**Attach bags with [`bag()`](../../reference/api/bag.md).** It returns the class at runtime (so [`@node`](../../reference/api/node.md)'s collection walk and its subclass check are unchanged) while *typing* as a bound instance — which is what the attribute genuinely resolves to, since `NodeData.__init__` replaces the class placeholder. Without it, a bag touched from an **annotated** method types as the class, so every field read looks like a [`setting[T]`](../../reference/api/setting.md) descriptor instead of a `T`; a bare `nms = NmsSettings` only type-checks in *unannotated* method bodies, which mypy skips by default. [`bag()`](../../reference/api/bag.md) replaces the four-line `if TYPE_CHECKING: ... else: ...` alias the framework itself still uses for [`BaseNode.props`](../../reference/api/BaseNode.md#props).

**Alias a shared bag under one accessor name, always.** The descriptors inside `NmsSettings` are *shared objects*, and [`@node`](../../reference/api/node.md) re-stamps `_setting_key = f"{accessor}.{field}"` on them for every node that declares the bag. Re-stamping is idempotent only while the accessor name is identical. Alias the same class as `nms` on one node and `suppression` on another and the key flips depending on which node was decorated last — a silent, import-order-dependent corruption of both nodes' storage keys. Nothing raises; the conflict check only catches an accessor *shadowing* an inherited bag without subclassing it.

**[`@node`](../../reference/api/node.md) derives the namespace automatically.** From a node's `registry_key`:

```text
example key: haybale-core:node:transform
  → namespace: haybale_core.node.transform
  → field key: haybale_core.node.transform.filter.threshold
```

You never hand-write these — they are what TOML and the registry use under the hood.

**[`setting()`](../../reference/api/setting.md) parameters.**

| Parameter | Effect |
|---|---|
| `default` | Default value (positional, required) |
| `label` | Display name in the panel |
| `description` | Tooltip text |
| `category` | Panel grouping (collapsible group) |
| `order` | Sort order within category |
| `min` / `max` | Numeric bounds, folded into `widget_config["properties"]` |
| `widget` | Explicit widget contract — a `{"key", "config"}` dict from `WidgetCls.config(...)`. Wins outright over the field IType's declared default widget |
| `widget_config` | Bare property overrides layered on top of whichever widget was selected (IType default or explicit `widget=`) — e.g. `{"options": [...]}` for a [`CHOICES`](../../reference/api/types.md#choices) field |
| `mirrors` | Source descriptor or full key, on a DIFFERENT class — same effect as [`shadow()`](../../reference/api/shadow.md) directly |
| `ui_state` | Initial [`UiState`](../../reference/api/UiState.md) (`NORMAL`/`DISABLED`/`HIDE_WIDGET`/`HIDDEN`) seed — controls widget presentation and rendering |
| `promotable` | Which port directions this field may be promoted to (default `ALL`) |
| `store` | [`StoreStrategy.ALWAYS`](../../reference/api/StoreStrategy.md#always) (default) or [`StoreStrategy.NEVER`](../../reference/api/StoreStrategy.md#never), for a value the node works out itself. A `NEVER` field's value is left out of the saved graph (its promotion is still saved), an edit to it through the edit route marks nothing unsaved and adds no undo step, and its row shows no `•` or Reset. A mirror takes its source's choice unless given one; any other [`StoreStrategy`](../../reference/api/StoreStrategy.md) raises `TypeError` |
| `validator` | `Callable(value) -> bool`; return `False` to reject. Checked before `setattr` |
| `metadata` | Arbitrary dict attached to the descriptor as `._metadata` |

**Widget selection is a stamped port contract (ADR 0017).** Every [`setting()`](../../reference/api/setting.md)
descriptor computes plain `widget_key: str` / `widget_config: dict`
attributes exactly **once** — at class-definition time (`__set_name__`) for a
class-body field, or at construction time for a registry-built one (`registry.define(...)`,
file auto-define). Nothing re-resolves at render time. Precedence:

1. An explicit `widget=WidgetCls.config(...)` dict, if given — wins outright.
2. Otherwise, the field's IType's own declared identity
   ([`@type(widget_key=..., widget_config=...)`](../../reference/api/type.md)) — e.g. [`CHOICES`](../../reference/api/types.md#choices) declares
   `widget_key=MENU_WIDGET`, [`COLOR`](../../reference/api/types.md#color) declares a color-picker key, plain
   [`FLOAT`](../../reference/api/types.md#float)/[`INT`](../../reference/api/types.md#int) declare a NumberDrag key, [`BOOL`](../../reference/api/types.md#bool) a toggle key.
3. `min`/`max` and any `widget_config=` you pass are folded into
   `widget_config["properties"]` on top of the IType's own declared
   properties.

There is no `choices=` parameter and no string `widget="color"` /
`widget="label"` shorthand — both were deleted. For a read-only label use
`widget=LabelWidget.config()`; for a color field use [`setting[COLOR]`](../../reference/api/setting.md)
(its IType identity already selects the color picker, no `widget=` needed).

**Dropdowns use [`setting[CHOICES]`](../../reference/api/setting.md), options supplied per-use.** [`CHOICES`](../../reference/api/types.md#choices) is
a builtin [`IType(STRING)`](../../reference/api/IType.md) whose identity says "renders as a select" but
carries **zero options** — every declaration site supplies its own via
`widget_config={"options": ...}`. Three option shapes:

```python
from haywire.api import CHOICES

# Static list — value shown and stored as-is
algorithm = setting[CHOICES]('fast', widget_config={'options': ['fast', 'accurate']})

# Dict — {stored_value: display_label}
algorithm = setting[CHOICES](
    'fast',
    widget_config={'options': {'fast': 'Fast Mode', 'accurate': 'High Accuracy'}},
)

# Callable — resolved by MenuWidget at build and again each time the dropdown opens
# (use for dynamic lists from a registry; plugin-added entries appear automatically)
theme = setting[CHOICES]('', widget_config={'options': lambda: get_theme_registry().list_workbench_keys()})

# One-argument callable — receives the Settings bag that owns the field (None when
# there is none), so the list can follow a sibling setting. The default (bag=None)
# keeps it working where options are still called without arguments.
def list_source_options(bag=None):
    return list_sources(bag.backend if bag is not None else None)

source = setting[STRING]('', widget=MenuWidget.config(properties={'options': list_source_options}))

# A slow list (network discovery): keep `options` fast and put the query behind a
# refresh button. `refresh` is called like `options`, off the UI thread, on click only;
# `refresh: True` calls `options` again. With `refresh`, opening the dropdown re-reads
# nothing: `options` fills it once at build, the button is the only update.
source = setting[STRING]('', widget=MenuWidget.config(
    properties={'options': known_sources, 'refresh': find_sources}))
```

Every reader of `options` (the widget, Farmhand's `inspect_node`) resolves it through
`haywire.core.types.utils.resolve_options`, so they all see the same list. On a refresh the
current value stays listed even when the callable no longer returns it.

**Choices that follow a library's state.** A menu reads its choices, and the label of
its current value, when it is built. A callable without `refresh` is read again when
the dropdown opens. When the state the choices come from changes (a device plugged in,
a gate's health, a model downloaded), the library calls the node's `redraw()`, from any
thread. That rebuilds the field wherever it is drawn: on the card, as a promoted setting
included, and in the Node Settings panel of every session that has the node selected. A
redraw in the same batch as a user's edit of the node rebuilds the card only, so the
field being typed in keeps its focus. See the node canon, *`redraw()` rebuilds every view
of the node*.

> **[`CHOICES`](../../reference/api/types.md#choices) stores a string.** It is a [`STRING`](../../reference/api/types.md#string) subtype, so whatever a field
> holds is serialized as text — which is what makes it the right home for an
> enum-backed setting, and the reason those enums are declared as `StrEnum`
> rather than `IntEnum` ([`LayoutDirection`](../../reference/api/LayoutDirection.md), `NodeDetail`, [`AccessTier`](../../reference/api/AccessTier.md)). The
> wire value is the enum's own `.value`, so adding a member later renumbers
> nothing in saved graphs. Pair each with a `coerce()` classmethod that
> degrades to a sane default rather than raising: a stale or hand-edited string
> reaches the render path, where an exception takes a node card down.


A real example from the codebase (`haywire/core/debug/debug_settings.py`):

```python
--8<-- "packages/haywire-core/src/haywire/core/debug/debug_settings.py:debug-settings-choices-example"
```

Because [`CHOICES`](../../reference/api/types.md#choices) carries identity STRING↔CHOICES adapters (both directions,
pure passthrough), a plain string port can connect to — or be promoted from —
a [`CHOICES`](../../reference/api/types.md#choices)-typed setting with no special-case handling.

**Reacting to a single field.** The `on_change='method'` string dispatch was retired (ADR 0013); use `_subscribe_field` — one adapter on the field's cell, so it hears every writer (local set, reset, registry write-through, and edge drives into a promoted port's shared cell):

```python
def post_init(self):
    self.filter._subscribe_field('scale', self._on_scale)

def _on_scale(self, value: float, old: float):
    self.cache.scaled = value * 2
```

`_unsubscribe(callback)` and `_cleanup()` detach it; registration is idempotent per (field, callback), and one callback may watch several fields.

**Panel rendering rules.** When the properties panel calls [`render_settings(ctx, node.filter, route=route_for(ctx))`](../../reference/api/render_settings.md):

- Every field renders a row, sorted by `(category, order, attr_name)` and grouped under collapsible category headers.
- A field's `_effective_ui_state()` controls chrome: `DISABLED` renders the widget non-interactive (greyed), `HIDDEN` removes the row entirely. [`watch()`](../../reference/api/watch.md) seeds `DISABLED`.
- Mirror fields ([`shadow()`](../../reference/api/shadow.md) / [`watch()`](../../reference/api/watch.md)) that are locally overridden show a `•` prefix and a reset button (`restart_alt` icon) that resets the field through the route (with `route=None`, through `obj._reset(attr_name)`).
- Each row produces this DOM structure (useful for tests):

```text
div[data-field="<attr_name>"]        ← row container (data-ui-state="normal"|"disabled"|"hidden")
  label                              ← field label (with • prefix if locally overridden)
  <widget>[data-value="..."]         ← current value, always readable via DOM
  button[restart_alt]                ← reset button (mirror fields, when overridden)
div                                  ← error container (populated on validation failure)
  label[data-error="true"]           ← error message (only when last write was rejected)
```

**Settings instance methods.** Reached through the accessor name (`self.filter._reset('threshold')`), each `_`-prefixed as above: `_reset(name)`, `_reset_all()`, `_is_locally_set(name)`, `_subscribe(callback)`, `_subscribe_field(field, callback)`, `_unsubscribe(callback)`. What each does is its docstring in `haywire/core/settings/settings.py`.

**Serialization.** Only locally-overridden values are serialized. Fields at their default are never stored:

```json
{
  "node_id": "abc123",
  "settings": {
    "filter": { "threshold": 0.8, "bg_color": "#ff0000" }
  },
  "store": { "execution_count": 42 }
}
```

The outer key is the accessor name; the inner dict maps field name → locally-set value.

**LibrarySettings registration.** A [`@settings`](../../reference/api/settings-function.md)-decorated class is picked up by `BaseRegistry`'s hot-reload machinery automatically when the library loads. No explicit `register_schema()` call is needed in normal usage. (For explicit registration in a `register_components()` override, see the LibrarySettings section in the example below.)

**Important ordering rule for [`shadow()`](../../reference/api/shadow.md) / [`watch()`](../../reference/api/watch.md) between modules.** A node class using [`shadow(MyLibSettings.api_url)`](../../reference/api/shadow.md) must be **defined after** `MyLibSettings`. The [`@settings(namespace='my_lib')`](../../reference/api/settings-function.md) decorator sets `_setting_key` on each descriptor at class evaluation time; if your node imports `MyLibSettings` later, that's fine — but if both live in the same module, declaration order matters.

**Promoting a setting to a port (field + direction).** A setting can be *promoted* to a DATA port so the graph can drive it or read it. Promotion is a **field + a direction**; the port and the setting become one cell, two views (the port borrows the setting's cell by reference — see [architecture §6.5](../../architecture/settings/settings-arch.md#65-promotion-field-direction) and [ADR 0014](../../adr/0014-promotion-as-direction.md)).

```python
from haywire.api.workbench import demote_setting, promote_setting
from haywire.api import PortType

promote_setting(node, "filter", "threshold", direction=PortType.INLET)   # edge drives the setting
promote_setting(node, "filter", "threshold", direction=PortType.OUTLET)  # setting drives downstream
demote_setting(node, "filter", "threshold")                              # remove the port
```

Eligibility is `eligible_promotion_directions(descriptor)` — purely the field's declared `promotable=` (see below); [`watch()`](../../reference/api/watch.md) seeds [`Promotable.OUTLET`](../../reference/api/Promotable.md#outlet) itself, so plain and [`shadow()`](../../reference/api/shadow.md) fields default to promotable either way and a [`watch()`](../../reference/api/watch.md) field is outlet only by declaration, not by a separate structural rule. Direction picks the port factory. In the settings panel a promoted **inlet** row replaces its widget with a "promoted" label (the graph owns the value); a promoted **outlet** row keeps its editable widget. `demote` shows the setting's own value again; an edge's value is never kept (ADR 0040). In the studio these live in the **Setting-row menu** (right-click a row's label in the properties panel: Promote to inlet / Promote to outlet / Demote / Reset); the pin's right-click keeps "Detach from setting".

**Serialization (ADR 0019).** Promotion state lives in the owning settings bag, not the port: `Settings._promoted_keys: dict[str, PortType]` (`storage_key → direction`) is the single source of truth. A bag's `_to_dict()` returns `{"values": {...}, "promoted": {storage_key: "inlet"|"outlet"}}` — **a promoted port is never serialized in the node's `ports` block**; it is regenerated on load by `regenerate_promoted_ports`, which walks `_promoted_keys` and calls [`promote_setting`](../../reference/api/promote_setting.md) for each entry (the same path an interactive promotion takes, so there is one creation path either way). This runs after settings restore and before edges wire, so a regenerated promoted inlet exists before any edge resolves against it. [`demote_setting`](../../reference/api/demote_setting.md) clears `_promoted_keys[storage_key]` in addition to removing the port — promote writes the record, demote clears it. A pre-ADR-0019 settings dict (the old flat `{field: value}` shape) is treated as incompatible: `_from_dict` raises `PromotedFormatError`, the node loader resets that bag to defaults and attaches a WARNING to the node rather than crashing.

**Restricting promotion (`promotable=`).** By default every writable setting can be promoted to an inlet or an outlet, and a [`watch()`](../../reference/api/watch.md) field to an outlet only. A field can narrow or remove that with the `promotable=` kwarg:

```python
from haywire.api import BOOL, CHOICES, NodeSettings, Promotable, setting

class depth(NodeSettings):
    # Restart-required pipeline parameter: an EDGE would imply live control
    # the hardware can't deliver, but a face widget is harmless — so CONFIG,
    # not NONE. See "Live vs rebuild-category settings" below.
    preset_mode = setting[CHOICES](
        "HIGH_DENSITY",
        label="Preset Mode",
        promotable=Promotable.CONFIG,
    )

class stream_flags(NodeSettings):
    # Display-only: written by node code from a callback edge, never by the
    # user and never by the graph. No direction is meaningful — this is what
    # NONE is for.
    want_depth = setting[BOOL](False, label="Depth Requested", promotable=Promotable.NONE)
```

[`Promotable`](../../reference/api/Promotable.md) is a Flag: `NONE` / `INLET` / `OUTLET` / `CONFIG` / `INPUT` (= `INLET | CONFIG`) / `ALL` (default). Effective eligibility is purely the declared flag — [`watch()`](../../reference/api/watch.md) seeds [`Promotable.OUTLET`](../../reference/api/Promotable.md#outlet) itself, so there's no separate structural rule to intersect with. The single source of truth is `eligible_promotion_directions()` in `haywire.core.node.promotion` — the Setting-row menu hides ineligible entries and [`promote_setting()`](../../reference/api/promote_setting.md) raises [`Refusal`](../../reference/api/Refusal.md) for them, whether the call is interactive or from the load-time regeneration pass.

**Live vs rebuild-category settings.** A node wrapping an external library (a camera, a model, a tracker) has two kinds of field, and they want different `promotable=`:

| | Read | Declare | Why |
|---|---|---|---|
| **live** | every frame, off the running object | [`Promotable.ALL`](../../reference/api/Promotable.md#all) | an edge genuinely drives it |
| **rebuild-category** | once, when the object is constructed | [`Promotable.CONFIG`](../../reference/api/Promotable.md#config) | an edge would silently do nothing until the next restart |

The distinction is a fact about the wrapped library, not a judgement — find the attribute's read site. A value consumed in a constructor or a `setup()` is rebuild-category; one read inside a per-frame `process()`/`read()` is live.

Reach for [`Promotable.NONE`](../../reference/api/Promotable.md#none) only when *no* direction is meaningful — a display-only field whose sole writer is node code. Restart-required is **not** a reason for `NONE`: a promoted CONFIG port is pinless and takes no edge, so it is a face widget and nothing more. `NONE` would forbid that harmlessly-useful widget along with the misleading inlet.

**Seeded promotion — an author-chosen default face (`promote_default=`).** A node arrives with the face its author intended, while the user stays free to demote. Declare it on the field:

```python
class device(NodeSettings):
    mxid = setting[STRING](
        "",
        label="Device MXID",
        widget=MenuWidget.config(properties={"options": _list_available_mxids}),
        promote_default=PortType.CONFIG,   # on the node face by default
    )
```

The seed is a **default, not a policy**. It is written into `_promoted_keys` when the bag is constructed, and `_from_dict` clears that block before restoring — so a saved graph always wins, *including when what it saved is the absence of a promotion*. That is what makes a demotion stick: the user demotes, saves, and the saved block simply has no record for that field. A bag a saved graph never mentions keeps its seeds, so a library adding a bag later still gets its intended face.

`promote_default` must be a direction `promotable=` allows; a contradiction raises at class-definition time rather than when one node fails to build.

**Do not hand-write `bag._promote(...)` in node code.** In `post_init()` it is an outright bug: that hook runs on graph load too, *after* promotions are restored, so an unconditional promote silently re-promotes a field the user demoted and the demotion can never stick — `_promote()` is a no-op only when the field is *currently* promoted, and cannot tell "the user demoted this" from "nobody has decided yet". `init()` avoids that (it runs only on a fresh drop) but still spreads a declaration across two places. The imperative call remains available for genuinely dynamic cases.

**Hearing promotion changes (`_subscribe_promotion`).** A bag announces when one of its fields is promoted, demoted, or restored from a saved graph in a different state: `bag._subscribe_promotion(cb)` with `cb(name, direction)`, where `direction` is the port direction or `None` for a demotion (removed via `_unsubscribe_promotion` / `_cleanup()`). It is a channel of its own, like the UI-state channel: it never fires for a value change, and value subscribers never hear it. Every route that changes a promotion record goes through the bag, so the Setting-row menu, Farmhand, undo and graph load all reach it. Use it when a node works out only what is promoted — Split Path computes only promoted parts, calls `run_again()` when a part is promoted and resets it to its placeholder when it is demoted:

```python
def post_init(self) -> None:
    self.parts._subscribe_promotion(self._on_promotion)

def _on_promotion(self, name: str, direction: PortType | None) -> None:
    if direction is None:
        self.parts._reset(name)   # back to "<promote to evaluate>"
    else:
        self.run_again()          # fill the new part on the next run
```

**Presentation state ([`UiState`](../../reference/api/UiState.md): `ui_state=` / `enabled_when` / `visible_when`).** A setting has a four-valued presentation state in the panel — [`UiState.NORMAL`](../../reference/api/UiState.md#normal) (rendered, interactive), [`UiState.DISABLED`](../../reference/api/UiState.md#disabled) (rendered but non-interactive: Quasar `:disable` where the widget root supports it, the §2.11 opacity treatment otherwise), [`UiState.HIDE_WIDGET`](../../reference/api/UiState.md#hide_widget) (the row keeps its label and Setting-row menu, so the field stays promotable, but draws no widget — for a field whose value means nothing in the panel, such as a path a node only hands on), and [`UiState.HIDDEN`](../../reference/api/UiState.md#hidden) (the row is not rendered at all; a category whose rows are ALL hidden hides its header too). DISABLED means *exists but locked*; HIDDEN means *does not apply right now* (e.g. a manual-focus value while focus mode is AUTO). This is purely a panel-display concern: node code and any direct `setattr` keep working regardless of state; there is no write guard in the settings layer, values keep serializing normally, and the state itself is never persisted.

Three composable sources, combined by **severity max** (`NORMAL < DISABLED < HIDE_WIDGET < HIDDEN` — [`UiState`](../../reference/api/UiState.md) is an `IntEnum` in that order):

```python
from haywire.api import BOOL, CHOICES, FLOAT, NodeSettings, UiState, setting

class color(NodeSettings):
    enable_color = setting[BOOL](True, label="Enable Color")
    focus_mode = setting[CHOICES]("AUTO", label="Focus Mode",
                                  widget_config={"options": ["AUTO", "MANUAL"]})

    # Declarative DISABLE: locked whenever enable_color != True. Same-bag
    # only, exact-match only (no predicates). Live — toggling enable_color
    # in the panel immediately disables exposure, no redraw needed.
    exposure = setting[FLOAT](
        20000.0,
        label="Exposure",
        metadata={"enabled_when": ("enable_color", True)},
    )

    # Declarative HIDE: the row disappears whenever focus_mode != "MANUAL".
    # Same tuple shape and same-bag/exact-match contract as enabled_when.
    manual_focus = setting[FLOAT](
        0.0,
        label="Manual Focus",
        metadata={"visible_when": ("focus_mode", "MANUAL")},
    )

    # Imperative seed: starts disabled until something says otherwise.
    manual_gain = setting[FLOAT](1.0, label="Manual Gain", ui_state=UiState.DISABLED)
```

```python
# Runtime API on any Settings instance — for gating driven by something
# OTHER than a sibling setting (e.g. a different node's wiring state):
bag._set_ui_state("manual_gain", UiState.NORMAL)          # re-enable
bag._ui_state("manual_gain")                              # imperative state only
bag._effective_ui_state("manual_gain")                    # composed (use this)
bag._set_ui_state_all(UiState.DISABLED)                   # bulk: every field on the bag
bag._set_ui_state_all(UiState.HIDDEN, category="Manual")  # bulk: one category only
```

`_effective_ui_state(name)` is the **single composition oracle** — severity max of the imperative state, `enabled_when` (contributes at most DISABLED), and `visible_when` (contributes HIDDEN). Both the panel's row rendering and the Setting-row menu consume it, so they can never disagree. `category=` on the bulk setter is purely a *selector* over the fields' declared `category=` — a category carries no state of its own; header visibility is derived from its rows.

**One channel per concern.** `_set_ui_state` announces transitions on a dedicated UI-state channel (`bag._subscribe_ui_state(cb)` with `cb(name, state)`, removed via `_unsubscribe_ui_state` / `_cleanup()`), which the panel subscribes to. It never fires the field's cell event — the cell event keeps meaning exactly "the value changed", so value subscribers (widgets, node live-control handlers, promoted ports) are structurally incapable of hearing chrome changes. This mirrors NiceGUI's own design, where `enabled` and `value` are independent bindable properties. `_set_ui_state` is transition-only: redundant calls fire nothing, so recomputing state in a hot path is free in steady state. Declarative (`enabled_when`/`visible_when`) re-evaluation does NOT ride this channel — a controller-value change is a genuine cell event, and the panel's per-row controller subscription handles it.

`enabled_when` and `visible_when` are `(field_name, expected_value)` tuples stored in `metadata` — string field references, not validated at class-definition time. If the referenced field doesn't exist on the same bag, the panel logs a warning at row build and the field renders normally (never auto-gated) rather than raising; `_effective_ui_state` skips the broken gate silently. Both only ever express a same-bag relationship; cross-bag or cross-node gating (e.g. one node's callback-edge wiring determining another's field state) uses `_set_ui_state` from whatever code owns that external state.

**Promotion interplay with [`UiState`](../../reference/api/UiState.md).** The Setting-row menu never renders for HIDDEN rows (the row itself isn't rendered); DISABLED fields stay promotable. Structural eligibility (`promotable=`, `eligible_promotion_directions()`) and load-time port regeneration ignore UiState entirely — hiding never unpromotes, and a linked inlet on a hidden field keeps driving the value (the port stays visible on the canvas).

No part of this mechanism is persisted — presentation state is always transient, recomputed at construction (`ui_state=` seed) or by whatever runtime code calls `_set_ui_state`.

## 3aa. Fields that can hold nothing — `OPTIONAL[T]`

A settings field always holds a value; there is no null. When you wrap a library
whose parameter is `Optional[T]`, "don't pass this at all" is a state you need
and cannot express with a plain field — and `_is_locally_set()` **cannot** stand
in for it (a write equal to the resolved value records no opinion, so the answer
depends on the route the user took, not on what they chose).

Say it in the type instead:

```python
from haywire.api import BOOL, FLOAT, INT, OPTIONAL

class nms(NodeSettings):
    # Rests absent. None means "leave the wrapped library's own default alone".
    eta = setting[OPTIONAL[FLOAT]](None, min=0.0, max=1.0, label="Eta")

    # Rests at a value, and can still be cleared. Reset returns to -1;
    # "Set to none" clears to absence — two different verbs, both in the menu.
    min_steps_alive = setting[OPTIONAL[INT]](-1, min=-1, max=100, label="Min Steps Alive")

    show_bounding_box = setting[OPTIONAL[BOOL]](None, label="Show Bounding Box")
```

The worker reads the bare value or `None`, and passes only what is present:

```python
kwargs = {k: v for k, v in {"eta": self.nms.eta, "top_k": self.nms.top_k}.items()
          if v is not None}
opts = NMSOptions(**kwargs)
```

**Declare the parameter's real range.** Because absence lives outside the value
domain, `min`/`max` describe the values the parameter actually accepts. There is
no sentinel to make reachable, so no reason to widen a range to admit one.

**What the panel does.** Present, the row renders the **element type's own
widget** — an [`OPTIONAL[BOOL]`](../../reference/api/types.md#optional) is a switch, an [`OPTIONAL[VEC3F]`](../../reference/api/types.md#optional) is a
[`VectorWidget`](../../reference/api/VectorWidget.md). Absent, that widget is replaced by a `none` cell, framed and
sized like a value widget so the column doesn't jump, in muted italics so it
doesn't read as a value. (Absence must *look* absent: a `None` cell renders as
`0` through the usual converter, which would lie about the value.)

Clicking the `none` cell enters a value — in order: an explicit
`widget_config={"restore": …}`, else the field's own non-absent default, else the
element IType's default. It is deliberately **not** "the last value you had" —
that memory would die on every panel redraw.

Going the other way is a **Setting-row menu** act, not a widget one. The menu
already owns the reset-shaped verbs, so the widget adds no clear button:

| Declared default | Menu offers | Lands on |
|---|---|---|
| absence (`None`) | *Reset to default* alone | absence |
| a value (`-1`) | *Reset to default* **and** *Set to none* | `-1` / absence |

The two only appear together when they genuinely differ, and each carries a
tooltip saying where it lands.

**Three rules to know.**

- **A `validator=` constrains the *present* domain only.** Write it for the
  wrapped type (`lambda v: 0.0 <= v <= 1.0`); the framework lifts it once at
  declaration so absence is always admissible.
- **It promotes like any other field.** `promotable` defaults to `ALL`, and
  eligibility never depends on the current value. The pin carries the
  **element** type — an [`OPTIONAL[INT]`](../../reference/api/types.md#optional) field becomes an [`INT`](../../reference/api/types.md#int) pin — so it
  connects to whatever [`INT`](../../reference/api/types.md#int) connects to, adapters included.
- **[`OPTIONAL[OPTIONAL[T]]`](../../reference/api/types.md#optional) raises.** Absence has no degrees.

**What crosses an edge.** Absence travels on the *sink's* ability to hold it,
not on the declared type:

| link | present | absent |
|---|---|---|
| `OPTIONAL → OPTIONAL` | flows | **arrives as `None`** |
| `OPTIONAL → INT` (or via an adapter) | flows / converts | **skipped** — the sink keeps its last value |

The second row is not a nicety. [`INTField`](../../reference/api/INTField.md) coerces with `int(value)`, so
forwarding `None` there would raise from inside propagation, far from whatever
caused it. "Nothing to say this frame" is also the honest downstream reading of
*don't pass this parameter* — a downstream node has its own optional field and
its own decision.

See [ADR 0033](../../adr/0033-absence-is-a-type.md) for why absence is a type
rather than a flag on [`setting()`](../../reference/api/setting.md), and the glossary's **absence** entry for how
it differs from **unset**.

## 3b. Mirroring a graph setting from a node bag

A graph owns one framework-provided settings bag, `graph.props` (a `GraphProperties` instance), accessed the same way `node.props` is. Its `default_skin` field shadows the framework's studio-skin default via an ordinary [`shadow()`](../../reference/api/shadow.md) — nothing new there. What's new is the **other** direction: a node field mirroring a field on the graph bag, so the resolution order becomes **framework default < graph opinion < node opinion**. `GraphProperties` also shadows `EdgeDefaultSettings.arrow` and `EdgeDefaultSettings.width` as `edge_arrow` and `edge_width` (ADR 0045).

```python
from haywire.api import NodeSettings
from haywire.core.settings.descriptor import graph
from haywire.core.graph.properties import GraphProperties

class NodeProperties(NodeSettings):
    skin = graph(
        src=GraphProperties.default_skin,
        label="Skin",
        category="appearance",
        # Mirrors inherit IType from src, but NOT its per-setting widget_config —
        # options must be re-supplied here.
        widget_config={"options": _node_skin_choices},
    )
```

This is the actual declaration `NodeProperties.skin` uses (ADR 0022).

**Tier semantics, per hop.** Each hop in the chain (framework → graph, graph → node) independently follows "unset tracks, set ignores": while a field has no local override, it live-tracks the tier below it; a local write wins and the field stops tracking; `reset()` returns to *whatever the tier below currently holds* (not the framework default, unless the tier below is itself unset all the way down). A framework change only reaches an unset node field by passing through an unset graph bag first — a graph-level opinion is a genuine dam in the chain.

**When to use `graph()` vs [`shadow()`](../../reference/api/shadow.md)/[`watch()`](../../reference/api/watch.md).** Use [`shadow()`](../../reference/api/shadow.md)/[`watch()`](../../reference/api/watch.md) when the source field lives on a `FrameworkSettings` or [`LibrarySettings`](../../reference/api/LibrarySettings.md) schema (registry-backed, has a `_setting_key`). Use `graph()` when the source lives on a `GraphSettings` bag. The two are not interchangeable: `graph()` validates its `src` eagerly (`TypeError` at class-definition time unless `src`'s owner is a `GraphSettings` subclass), and a [`shadow()`](../../reference/api/shadow.md) mistakenly pointed at a `GraphSettings` field fails loudly at bag-construction time instead of silently never tracking.

**Headless / detached bags.** A `graph()` field's mirror is only live when its bag can reach a graph (`node.wrapper.graph`, for a [`NodeSettings`](../../reference/api/NodeSettings.md) bag). A bag built without a node, or a node not yet attached to a graph, sees the field hold its plain descriptor default — not a fallback resolution of the framework value. This is deliberate (ADR 0022): no production code path constructs such a bag, since a [`NodeWrapper`](../../reference/api/NodeWrapper.md)'s graph is a required constructor argument.

**Declaring your own `GraphSettings` bag.** Only one bag exists today (`GraphProperties`); a library adding its own graph-scoped bag is out of scope for now (see ADR 0022's rejected alternatives — the hot-reload lifecycle for library-registered graph bags was judged not worth the risk yet).

## 3c. Edge style bags

A wire type can let the user style each of its edges. Declare an [`EdgeSettings`](../../reference/api/EdgeSettings.md) subclass with the fields the user may set, and name it in the wire type's `style`. The field defaults are the wire type's look; each edge saves only the values the user set, under its `"style"` key (ADR 0047).

```python
from haywire.api import (
    ARROW_HEAD_WIDGET,
    CHOICES,
    COLOR,
    FLOAT,
    NO_ARROW_HEAD,
    STRING,
    EdgeSettings,
    WireRole,
    WireType,
    dash_choices,
    setting,
)


class NoteStyle(EdgeSettings):
    color = setting[COLOR]("#8e8e8e", label="Colour")
    width = setting[FLOAT](2.0, label="Width", min=0.5, max=12.0)
    dash = setting[CHOICES]("solid", label="Dash", widget_config={"options": dash_choices})
    arrow_start = setting[STRING](NO_ARROW_HEAD, label="Start Head", widget={"key": ARROW_HEAD_WIDGET})
    arrow_end = setting[STRING]("arrow", label="End Head", widget={"key": ARROW_HEAD_WIDGET})


class NoteWire(WireType):
    role = WireRole.VISUAL
    style = NoteStyle
```

The canvas draws five field names (`haywire.core.edge.style.STYLE_FIELDS`):

| Field | Value |
|---|---|
| `color` | a colour string; replaces the pin gradient |
| `width` | px; replaces the graph's edge width |
| `dash` | a key of `DASH_PATTERNS` (`solid`, `dashed`, `dotted`); replaces the adapter-chain dash |
| `arrow_start`, `arrow_end` | a head name from the arrow-head vocabulary, or `"none"` |

A field the bag does not declare falls back to the graph's edge defaults: for heads, per end, to the computed head at the end the wire type's `arrow_at` names. Other fields are saved but not drawn. The edge menu and the Edge inspector show the bag. An edge holds its bag only while it validates; while it fails, its saved values wait unchanged.

## 3d. Showing progress — `ProgressSettings`

A node whose work is slow — a blocking API call, a local model inference, a long loop — can show a progress bar on its card. It is opt-in: the framework shows nothing on its own, because only the node's code knows which part of its work is slow.

```python
from haywire.api import ProgressSettings, bag, progress_field

class DetectorProgress(ProgressSettings):
    main = progress_field("Progress")
    sub = progress_field("Step")

@node(...)
class Detector(DataNode):
    progress = bag(DetectorProgress)     # bag(): typed inside an annotated worker

    def worker(self, context: ExecutionContext, files: list) -> str | None:
        for f in self.progress.track("main", files, "processing"):           # fills by share passed
            for chunk in self.progress.track("sub", load(f), f"loading {f}"):
                decode(chunk)

        with self.progress.busy("main", "inferring"):                         # sweeps
            boxes = self._model(frame)

        with self.progress.busy("main", "download") as span:                  # not a loop
            fetch(url, on_progress=span.step)
        return boxes
```

- [`progress_field()`](../../reference/api/progress_field.md) is [`setting[PROGRESS]`](../../reference/api/setting.md) declared `promotable=Promotable.CONFIG` and seeded to config: each bar is a card row the user can demote to hide, never a pin. [`ProgressSettings`](../../reference/api/ProgressSettings.md) itself declares no field; your subclass holds the bars and may be shared between nodes under any accessor name. An inner `class progress(ProgressSettings)` works too, but mypy then types `self.progress` as the class inside an annotated worker — attach with [`bag()`](../../reference/api/bag.md) instead.
- Ending a block or a `track()` loop — also by an exception or `break` — resets that bar to its idle default, so a save between blocks stores nothing.
- Blocks on different bars nest; on the same bar, any end resets it. A field name that is not a progress field raises `ValueError`; a field named `busy` or `track` raises `TypeError`.
- `track()` takes its fraction from `len()`, or `total=`; without either the bar sweeps.
- Both work from any thread the node owns, so a node that waits for an answer on its own thread shows it the same way.
- `span.step()` drops writes closer than 50 ms unless the label changes; call it as often as you like.

## 3a. Using `LibrarySettings` from a State, Editor, or Panel

Hold a [`LibrarySettings`](../../reference/api/LibrarySettings.md) instance the same way you'd hold any other dependency: construct it once, read fields off it. No injection, no setup call.

```python
from haybale_mylib.settings import MyLibSettings

class MyState(AppState):
    def on_enable(self):
        self.settings = MyLibSettings()
        # use it:
        port = self.settings.port
        # writes persist to workspace TOML automatically:
        self.settings.port = 8080
```

That's the whole API. Reads resolve through the chain (default → global → workspace → local override); writes go straight to the workspace TOML.

### Where you can construct it

| Location | OK? |
|---|---|
| `AppState.__init__` or `on_enable` | Yes |
| `Editor.__init__` or any editor method | Yes |
| `Panel.__init__` or any panel method | Yes |
| Inside a node worker, callback, or event handler | Yes |
| Module/class top level (at import time) | **No** — see below |

The rule: any code that runs *after* the owning library finishes loading can construct that library's settings. Everything listed above runs later than that, so you don't need to think about timing.

### What doesn't work, and why

**Module/class top level.** This runs at import time, before the library has loaded:

```python
from haybale_mylib.settings import MyLibSettings

class MyPanel(Panel):
    settings = MyLibSettings()   # ✗ runs at class-definition time

settings = MyLibSettings()       # ✗ runs at module import time
```

These do **not** crash — and that's the danger. You get a silently degraded instance: reads always return defaults, writes don't persist to TOML, and the instance is never upgraded once the library loads. Your settings appear to "work" in dev (defaults look fine) and quietly lose user data in production.

Move the call into a method (`__init__`, `on_enable`, a render method — anything that runs later) and it works correctly.

### Using one library's settings from another library

If your library reads settings from a sibling library, declare it as a dependency:

```python
@library(id="my_lib", ...)   # linked_libraries live in haybale.toml
class Library(BaseLibrary):
    ...
```

This is enough — the framework will load `other_lib` first, so by the time your code runs you can construct `OtherLibSettings()` like any other. Without the `dependencies=` entry, load order is undefined.

### Multiple holders are fine

Constructing `MyLibSettings()` in a State and again in an Editor (or anywhere else) gives you two separate instances — there's no singleton. That's intentional and safe: the persisted values live on the shared registry, not on the instances. A write through one holder is visible to the other on its next read.

```python
# In MyState.on_enable:
self.settings = MyLibSettings()
self.settings.port = 8080         # routed through the registry → workspace TOML

# In MyEditor.on_enable (any time, before or after):
self.settings = MyLibSettings()
print(self.settings.port)         # → 8080 (resolved fresh from the registry)
```

Each holder subscribes independently if it wants change notifications — there's no cross-instance piggybacking.

### Subscribing to changes

If you want to react to a setting being changed (by the user, by another panel, by a TOML edit), subscribe:

```python
def on_enable(self):
    self.settings = MyLibSettings()
    self.settings._subscribe(self._on_setting_changed)

def _on_setting_changed(self, name, value, old):
    if name == 'port':
        self.reconnect()
```

The callback fires on any change — local writes, global writes from other places, TOML reload. You only get notifications while you hold a reference to your settings instance, so keep it on `self`.

## 4. Live examples from the codebase

**LibrarySettings** — source: `barn/haybale-testing/haybale_testing/settings/testing.py`

`TestingSettings` demonstrates the full [`@settings`](../../reference/api/settings-function.md) / [`LibrarySettings`](../../reference/api/LibrarySettings.md) surface: [`FLOAT`](../../reference/api/types.md#float), [`INT`](../../reference/api/types.md#int), [`STRING`](../../reference/api/types.md#string), [`BOOL`](../../reference/api/types.md#bool), [`CHOICES`](../../reference/api/types.md#choices), [`COLOR`](../../reference/api/types.md#color), [`VEC2I`](../../reference/api/types.md#vec2i), [`VEC3F`](../../reference/api/types.md#vec3f) field types, `min`/`max`, `widget_config`, `category`:

```python
--8<-- "barn/haybale-testing/haybale_testing/settings/testing.py:testing_settings"
```

from: `TestingSettings` — registry_key: `haybale-testing:setting:TestingSettings`

**NodeSettings with every descriptor** — source: `barn/haybale-testing/haybale_testing/nodes/testbed/settings_probe.py`

`SettingsProbeNode.example` exercises every [`setting()`](../../reference/api/setting.md) type, [`shadow()`](../../reference/api/shadow.md), [`watch()`](../../reference/api/watch.md), and `validator` in one inner class:

```python
--8<-- "barn/haybale-testing/haybale_testing/nodes/testbed/settings_probe.py:settings_node_class"
```

from: `SettingsProbeNode` — registry_key: `haybale-testing:node:SettingsProbeNode`

What these examples exercise:

| Concept | Where it shows up |
|---|---|
| [`@settings(namespace=..., label=...)`](../../reference/api/settings-function.md) on [`LibrarySettings`](../../reference/api/LibrarySettings.md) | `TestingSettings` |
| [`setting[FLOAT]`](../../reference/api/setting.md) with `min`/`max` | `default_intensity` |
| [`setting[INT]`](../../reference/api/setting.md) with `min`/`max` | `default_count` |
| [`setting[STRING]`](../../reference/api/setting.md) plain | `default_label` |
| [`setting[CHOICES]`](../../reference/api/setting.md) with `widget_config={"options": [...]}` | `default_mode` |
| [`setting[BOOL]`](../../reference/api/setting.md) | `default_enabled` |
| [`setting[COLOR]`](../../reference/api/setting.md) (widget comes from the IType identity, no `widget=` needed) | `default_color` |
| [`setting[VEC2I]`](../../reference/api/setting.md) / [`setting[VEC3F]`](../../reference/api/setting.md) | `default_offset`, `default_position` |
| [`shadow()`](../../reference/api/shadow.md) — writable mirror, per-node override OK | `intensity`, `count_mirror`, … |
| [`watch()`](../../reference/api/watch.md) — mirror seeded DISABLED + outlet-only-promotable | `intensity_ro`, `count_ro`, … |
| `validator=` — rejects invalid values before write | `validated_string`, `clamped_positive`, `even_int` |
| Multiple field types in one [`NodeSettings`](../../reference/api/NodeSettings.md) inner class | `class example(NodeSettings)` |

For the resolution chain, registry mechanics, and TOML format, see [architecture/settings](../../architecture/settings/settings-arch.md). For non-node code that needs reactive access to your library's settings, instantiate its [`LibrarySettings`](../../reference/api/LibrarySettings.md) class directly: the registry is wired after the library loads, and `_subscribe(callback)` gives you change notifications.

---

## Quick reference

### Three descriptors

```python
from haywire.api import FLOAT, NodeSettings, setting, shadow, watch

class MyNode(BaseNode):
    class filter(NodeSettings):
        # Local
        threshold = setting[FLOAT](0.5, min=0.0, max=1.0, label='Threshold')

        # Writable mirror (per-node override OK)
        snap = shadow(CanvasSettings.snap_to_grid)

        # Mirror seeded DISABLED + outlet-only-promotable (still writable — convention, not enforced)
        log_to_file = watch(DebugSettings.log_to_file)
```

### Reset / introspect

```python
self.filter._reset('threshold')          # remove local override
self.filter._reset_all()
self.filter._is_locally_set('threshold')
self.filter._subscribe(lambda n, v, o: print(n, o, '→', v))
```

### Three containers per node

```python
self.cache.tmp = ...    # transient (not serialized, not visible)
self.store.count = 0    # persistent (serialized, not visible)
self.<accessor>.field   # serialized (only when overridden), visible in panel
```

### Library settings shorthand

```python
from haywire.api import LibrarySettings, setting, settings

@settings(namespace='my_lib')
class MyLibSettings(LibrarySettings):
    api_url = setting[str]('https://api.example.com', label='API URL')
```

Auto-registered when the library loads. Use as [`shadow(MyLibSettings.api_url)`](../../reference/api/shadow.md) from a node.
