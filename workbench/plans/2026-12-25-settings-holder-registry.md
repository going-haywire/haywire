# Which registry a cached settings holder reads (haywire#659): design

| | |
|---|---|
| Status | decided 2026-12-26 (1 c · 4 b, the owner; 2, 3 and 5 fall away); option c built in [PR-712](https://github.com/going-haywire/haywire/pull/712), no holder changed |
| Issue | [Issue-659](https://github.com/going-haywire/haywire/issues/659); found by [Issue-651](https://github.com/going-haywire/haywire/issues/651), worked around in the tests by [PR-656](https://github.com/going-haywire/haywire/pull/656) and [PR-677](https://github.com/going-haywire/haywire/pull/677) (#672) |
| Branch | `docs/settings-holder-registry-design` (this plan only) |
| Related | [Issue-678](https://github.com/going-haywire/haywire/issues/678) (ambient DI left changed by tests), in progress on `test/ambient-di-leaks`, which edits `tests/conftest.py` too |

## Summary

- **The mechanism.** A `LibrarySettings` or `FrameworkSettings` bag built with no arguments
  takes its class's `_registry` back-reference at that moment
  ([settings_library.py:81](../../packages/haywire-core/src/haywire/core/settings/settings_library.py#L81),
  [settings_framework.py:113](../../packages/haywire-core/src/haywire/core/settings/settings_framework.py#L113)).
  Every `SettingsRegistry` writes that back-reference when it registers a class
  ([registry.py:161](../../packages/haywire-core/src/haywire/core/settings/registry.py#L161)), and
  every new one re-registers every known `FrameworkSettings` class as it is built
  ([registry.py:125-132](../../packages/haywire-core/src/haywire/core/settings/registry.py#L125)).
  So the back-reference names **the registry built last**, and a bag keeps the one it got for
  as long as it lives.
- **The audit** finds 12 holders that cache a bag built this way and outlive the moment
  (skins, the graph canvas and its pan, minimap and overlay, the log editor, the logging
  configurator, the studio app, two audio nodes, the haystack state), plus 13 places that
  build one, read a value and drop it. Themes, panels and widgets don't hold one: they reach
  the library system's registry through the session context.
- **No user can hit it today.** Every production path that builds a second library system runs
  in a process of its own (`haywire docs`, `haywire verify`, the share flow, the publishing
  pipeline's docs step). Only the tests build two in one process (the farmhand server).
- **One test gap the fixes of #656 and #672 left:** they move the back-references of the
  `LibrarySettings` classes only. The `FrameworkSettings` classes (canvas, minimap, pan and
  zoom, debug, …) stay on whichever registry was built last on the worker, a bare
  `SettingsRegistry()` in a unit test included.
- **Options:** (a) the builder passes its registry, (b) leave it, one library system per
  process written down as an invariant, (c) a bag built without a registry reads the ambient
  settings registry, as node, graph and edge bags already do.
- **Recommended: c**, with the invariant of b written down. It turns the N class-level
  back-references into the one ambient the tests already move, closes the gap above, and needs
  no new pattern. Option a is the most code for the least effect: node, graph and edge bags
  stay ambient, so the tests keep `own_ambient_di` either way.

## 1. The audit

"With two systems" means: the session library system S is built first, then a second one F
(the farmhand server, `generate_docs()`), and nothing re-points the classes afterwards.

### 1.1 Holders that cache a bag

| # | Holder | Bag built at | What caches it, how long | Registry it reads with S, then F |
|---|---|---|---|---|
| H1 | `NodeSkin` (every skin of haybale-graph-editor) | [node_skin.py:57](../../barn/haybale-graph-editor/haybale_graph_editor/skins/node_skin.py#L57), `NodeSkinSettings()` | `SkinFactory._skin_instance_cache` ([factory.py:199-203](../../packages/haywire-core/src/haywire/ui/skin/factory.py#L199)), one instance per skin key for every node in every graph, until that skin reloads ([factory.py:310](../../packages/haywire-core/src/haywire/ui/skin/factory.py#L310)); the factory is a singleton of its injector ([config.py:350](../../packages/haywire-core/src/haywire/core/di/config.py#L350)) | F's, if the skin is first drawn after F was built: S's factory, F's registry. This is #651 |
| H2 | `GraphCanvasVue` | [canvas.py:107](../../packages/haywire-core/src/haywire/ui/components/graph/canvas.py#L107) `CanvasSettings()`, [:111](../../packages/haywire-core/src/haywire/ui/components/graph/canvas.py#L111) `EdgeDefaultSettings()`, [:117](../../packages/haywire-core/src/haywire/ui/components/graph/canvas.py#L117) `EditorPanZoomSettings()` | the canvas, built per graph editor by `GraphCanvasManager` ([graph_canvas_manager.py:353](../../barn/haybale-graph-editor/haybale_graph_editor/editors/graph_canvas/graph_canvas_manager.py#L353)); lives as long as the editor's page | F's, and the moment F is built, not when it registers a library: a `FrameworkSettings` class moves when any `SettingsRegistry` is constructed |
| H3 | `ZoomPanContainer` | [pan.py:68](../../packages/haywire-core/src/haywire/ui/components/zoom/pan.py#L68) `EditorPanZoomSettings()` | the editor's zoom container ([graph_canvas_manager.py:345](../../barn/haybale-graph-editor/haybale_graph_editor/editors/graph_canvas/graph_canvas_manager.py#L345)) | F's, as H2 |
| H4 | `MinimapCanvas` | [minimap.py:39](../../packages/haywire-core/src/haywire/ui/components/minimap/minimap.py#L39) `MinimapSettings()` | the zoom container ([pan.py:160](../../packages/haywire-core/src/haywire/ui/components/zoom/pan.py#L160)) | F's, as H2 |
| H5 | `DebugOverlay` | [debug_overlay.py:32](../../packages/haywire-core/src/haywire/ui/components/debug_overlay/debug_overlay.py#L32) `DebugOverlaySettings()` | the zoom container ([pan.py:161](../../packages/haywire-core/src/haywire/ui/components/zoom/pan.py#L161)) | F's, as H2 |
| H6 | `LogEditor` | [log_editor.py:83](../../barn/haybale-studio/haybale_studio/editors/log_editor.py#L83) `DebugSettings()` | the editor instance in its slot | F's, as H2 |
| H7 | `LoggingConfigurator` | [configurator.py:42](../../packages/haywire-core/src/haywire/core/debug/configurator.py#L42) `DebugSettings()`, the fallback when none is passed | its `LibrarySystemService` ([config.py:416](../../packages/haywire-core/src/haywire/core/di/config.py#L416)), for the system's life | Its own system's, but only by order: it is handed `settings_registry` and builds the bag bare just after that registry's constructor moved the class. Its test sets `DebugSettings._registry` by hand to get the same ([test_logging_configurator.py:23](../../tests/core/test_debug/test_logging_configurator.py#L23)) |
| H8 | `HaywireStudio` (the studio app) | [app.py:321](../../packages/haywire-studio/src/haywire_studio/app.py#L321) `DebugSettings()` | the app object, for the process; it has its own `library_service` ([app.py:263](../../packages/haywire-studio/src/haywire_studio/app.py#L263)) | F's, if F was built before the app wired its services |
| H9 | `AudioMixer` node | [audio_mixer.py:150](../../barn/haybale-audio/haybale_audio/nodes/audio_mixer.py#L150) `AudioSettings()` | the node instance (`hb_audio`), for the node's life | F's for a node built after F; the node's own bags read the ambient registry instead (see 2.4), so one node can read two registries |
| H10 | `DeviceOut` node | [device_out.py:241](../../barn/haybale-audio/haybale_audio/nodes/device_out.py#L241) `AudioSettings()` | as H9 | as H9 |
| H11 | `HaystackState` (an `AppState`) | [haystack_state.py:54](../../barn/haybale-haystack/haybale_haystack/states/haystack_state.py#L54) `HaystackSettings()` | the state, one per library state container, for the system's life; it also *writes* through the bag (`last_haystack_name`, `new_counter`) | The registry built last when the state was built: during its own system's enable, so its own, by order |
| H12 | `ExampleCache` (haybale-testing) | [example_cache.py:24](../../barn/haybale-testing/haybale_testing/states/example_cache.py#L24) `TestingSettings()` | keeps only the value (`capacity`), read once in `on_enable` | as H11; no bag outlives the call, listed because the value does |

### 1.2 Places that build a bag and drop it

These read the back-reference at the moment of the call, so with two systems they read the one
built last, but they cache nothing:
[activity.py:240](../../packages/haywire-core/src/haywire/core/farmhand/activity.py#L240),
[activity.py:340](../../packages/haywire-core/src/haywire/core/farmhand/activity.py#L340),
[arrange.py:58](../../packages/haywire-core/src/haywire/core/graph/arrange.py#L58),
[utils.py:133](../../packages/haywire-core/src/haywire/ui/utils.py#L133),
[undo/config.py:25](../../packages/haywire-core/src/haywire/core/undo/config.py#L25),
[devices_editor.py:419](../../barn/haybale-audio/haybale_audio/editors/devices_editor.py#L419),
[devices_state.py:870](../../barn/haybale-audio/haybale_audio/states/devices_state.py#L870),
[devices_state.py:883](../../barn/haybale-audio/haybale_audio/states/devices_state.py#L883),
[haystack_editor.py:445](../../barn/haybale-haystack/haybale_haystack/editors/haystack_editor.py#L445),
[haystack_editor.py:1053](../../barn/haybale-haystack/haybale_haystack/editors/haystack_editor.py#L1053),
[library_manager_state.py:51](../../barn/haybale-marketplace/haybale_marketplace/states/library_manager_state.py#L51),
[models_state.py:71](../../barn/haybale-models/haybale_models/states/models_state.py#L71),
and the farmhand tools, which read a bare `HaystackSettings()` while they handle a request
(why #656 could not clean up the source).

### 1.3 Not affected

- **Themes.** `AppShell` reads and follows the theme keys through
  `context.app.library_service.get_settings_registry()`
  ([shell.py:784](../../packages/haywire-core/src/haywire/ui/app/shell.py#L784),
  [shell.py:820](../../packages/haywire-core/src/haywire/ui/app/shell.py#L820),
  [shell.py:900](../../packages/haywire-core/src/haywire/ui/app/shell.py#L900)).
  `WorkbenchThemeSettings` and `NodeThemeSettings` are never built as bags; panels render them.
- **Panels.** Every settings panel takes the registry from the session context and renders the
  class's fields from that registry's cells, building no bag
  ([render_utils.py:204](../../packages/haywire-core/src/haywire/ui/panel/render_utils.py#L204);
  for example [app.py:56](../../barn/haybale-studio/haybale_studio/panels/properties/setting/app.py#L56)).
- **Widgets.** No widget holds a `LibrarySettings` or `FrameworkSettings` bag; the widget
  factory reads the bag of a promoted port's node.
- **Node, graph and edge bags** read the ambient registry, not the back-reference (2.4). They
  have the same "built last wins" property through a different global; the options below keep
  them as they are.

Only the repositories of this monorepo were searched. A library in another org repository that
builds a bare bag in a cached holder behaves as the holders above.

### 1.4 The test gap

`_snapshot_ambient_di` and `own_ambient_di` move the back-references of the `LibrarySettings`
classes only ([tests/conftest.py:196-218](../../tests/conftest.py#L196),
[tests/conftest.py:408-411](../../tests/conftest.py#L408)); `_ambient_settings_registry`
restores `FrameworkSettings._registry`, the base class's, not its subclasses'
([tests/conftest.py:228](../../tests/conftest.py#L228)). Building a `SettingsRegistry()` moves
every `FrameworkSettings` subclass (checked: after `a = SettingsRegistry(); b = SettingsRegistry()`,
`CanvasSettings._registry is b`). So on a worker that built the farmhand server, or ran any of the
22 test files that build a `SettingsRegistry()`, a canvas, minimap or log editor built later
reads that registry, and a write to the session's never reaches it. No test that writes one of
these settings and draws the holder is known to fail today; it is the #651 failure for the
framework classes, waiting for the order that shows it.

## 2. The existing patterns

How the codebase already gets a component the registry of the library system that built it.

1. **Provider parameters.** A DI provider names the registries a singleton needs, and the
   injector passes its own: `provide_skin_factory(skin_registry, widget_factory)`
   ([config.py:350-354](../../packages/haywire-core/src/haywire/core/di/config.py#L350)),
   `provide_node_factory(node_registry, macro_registry)`
   ([config.py:326](../../packages/haywire-core/src/haywire/core/di/config.py#L326)),
   `provide_library_state_container(state_registry)`
   ([config.py:274](../../packages/haywire-core/src/haywire/core/di/config.py#L274)). Each
   injector is one library system, so this is always the right system's.
2. **A factory passes what it holds to what it builds.** `SkinFactory` builds each skin with
   its own widget factory, `skin_cls(self._widget_factory)`
   ([factory.py:201](../../packages/haywire-core/src/haywire/ui/skin/factory.py#L201)). The
   service hands its registry to what it builds: `LoggingConfigurator(settings_registry)`
   ([config.py:416](../../packages/haywire-core/src/haywire/core/di/config.py#L416)).
3. **The builder stamps a reference.** The state container stamps each state with its
   dispatcher, `instance._dispatcher = weakref.ref(...)`, before `on_enable`
   ([container.py:184](../../packages/haywire-core/src/haywire/core/state/container.py#L184),
   [container.py:491](../../packages/haywire-core/src/haywire/core/state/container.py#L491)),
   so a state needs no constructor argument for it.
4. **The ambient context.** `haywire.core.di.context` holds one of each app-scoped service "for
   deep entity constructors that cannot receive these via constructor injection"
   ([context.py:1-9](../../packages/haywire-core/src/haywire/core/di/context.py#L1)). Its
   settings registry is set by the provider ([config.py:156](../../packages/haywire-core/src/haywire/core/di/config.py#L156)),
   so it too names the system built last. Node, graph and edge bags take it:
   [data.py:93-95](../../packages/haywire-core/src/haywire/core/node/data.py#L93),
   [base.py:163-169](../../packages/haywire-core/src/haywire/core/graph/base.py#L163),
   [edge_wrapper.py:339](../../packages/haywire-core/src/haywire/core/edge/edge_wrapper.py#L339).
   States resolve the rest of what they need from it in `on_enable`
   ([haystack_state.py:62-66](../../barn/haybale-haystack/haybale_haystack/states/haystack_state.py#L62)).
   `haywire.core.di.config` has a second, the global library system, which only
   `set_library_system` moves; `GraphCanvasManager` reads the registry through it
   ([graph_canvas_manager.py:321-323](../../barn/haybale-graph-editor/haybale_graph_editor/editors/graph_canvas/graph_canvas_manager.py#L321)).
5. **The session context.** UI code reaches its app's library system:
   `ctx.app.library_service.get_settings_registry()` (panels, `AppShell`, 1.3), and the graph
   editor takes the app's `skin_factory`
   ([graph_editor.py:1263](../../barn/haybale-graph-editor/haybale_graph_editor/editors/graph_editor.py#L1263)).
6. **A bag constructor's `registry`.** `Settings.__init__(registry, node)`
   ([settings.py:157](../../packages/haywire-core/src/haywire/core/settings/settings.py#L157))
   takes one, and node, graph and edge bags pass it. `LibrarySettings()` and
   `FrameworkSettings()` take no argument and use the back-reference.

What the code does **not** have, and no option below assumes: a registry per session, a
registry owned by a library, a way to register a settings class with more than one system on
purpose, or a check that refuses a second library system in a process.

## 3. Options

Each is judged by the #651 situation: S is built, then a second system F registers the same
classes, and a write to S must reach a holder S's code built.

The test for it can be cheap: a second `SettingsRegistry()` that registers the class
(`second.register_schema(NodeSkinSettings)`) moves the back-reference exactly as F does, without
building a second library system. CS-V8: no browser, no page; `NodeSkin.FOLD_INDENT` reads the
bag without drawing a card.

### Option a: the builder passes its registry

**What changes.**

1. `LibrarySettings.__init__` and `FrameworkSettings.__init__` take an optional
   `registry: SettingsRegistry | None = None`, the back-reference when it is left out
   (pattern 6). A library author can then bind a bag explicitly; the canon's "construct it
   once its library has loaded" stays.
2. Each cached holder is handed the registry by what builds it:
   - H1: `provide_skin_factory` takes `settings_registry` (pattern 1); `SkinFactory` gives it to
     each skin it builds (pattern 2, a second constructor argument of `BaseSkin`, or pattern 3,
     a stamp, which leaves the constructor of every skin in other repositories alone), and
     `NodeSkin` builds `NodeSkinSettings(registry=...)`.
   - H2 to H5: `GraphCanvasManager` passes the session's registry (pattern 5) to
     `ZoomPanContainer` and `GraphCanvasVue`, and the container to the minimap and overlay.
   - H6: the log editor takes it from its context (pattern 5). H7: `DebugSettings(registry=registry)`,
     the registry it already holds. H8: from `self.library_service`.
   - H9, H10: the node takes the registry its own bags got (the node is built through the
     ambient, pattern 4), so a node reads one registry.
   - H11, H12: the state takes it in `on_enable` (pattern 4) or is stamped by its container
     (pattern 3).
3. The places of 1.2 change too, or keep reading the back-reference.

**Scope** is the owner's (question 2): H1 alone (what the issue names), every holder of 1.1,
or 1.1 and 1.2.

**Cost.** One optional parameter on two public base classes, and a change in each holder: 1 to
12 holders and up to 13 call sites, in five libraries. `BaseSkin`'s constructor changes if the
skin gets it as an argument. The back-reference stays for every bag no one passes a registry,
so the two-system hazard stays for them, and node, graph and edge bags still read the ambient.

**Test.** Build `NodeSkin` through a `SkinFactory` given registry S; move the back-reference
(`second.register_schema(NodeSkinSettings)`); `S.set_global("ui.node.skin.fold_indent", 0)`;
`skin.FOLD_INDENT == 0`. Fails today (`12`). One such test per holder the scope covers.

### Option b: leave it; one library system per process is an invariant

**What changes.** Nothing in the code. The invariant is written where an author reads it: the
setting canon's *construct a library's bag after its library has loaded*
([setting-canon.md:72](../../docs/components/settings/setting-canon.md)) and the library
system's architecture page: a process runs one library system; a second (docs, verify, the
share flow) runs in a process of its own, as each of them already does. The tests close the
gap of 1.4: `_snapshot_ambient_di`, `_restore_ambient_di` and `own_ambient_di` move the
`FrameworkSettings` subclasses too.

**Cost.** None in the code. The tests keep moving N class-level globals plus the ambient, and
any future fixture that builds a second system must remember all of them (the insight
[project_settings_registry_construction_side_effects.md](../../.insights/project_settings_registry_construction_side_effects.md)
already records three rounds of this). A library that one day needs two systems in a process
(an in-process docs build, a second studio in a test server) reopens the question.

**Test.** The production code has nothing new to test. For the gap: build the session
`library_system`, build a `SettingsRegistry()`, take `own_ambient_di`; `CanvasSettings()._registry`
is the session's, and a `set_global` on it reaches `CanvasSettings().<field>`. Fails today.

### Option c: a bag built without a registry reads the ambient one

**What changes.** `LibrarySettings()` and `FrameworkSettings()` with no registry take the
ambient settings registry of `haywire.core.di.context` (pattern 4), as node, graph and edge bags
already do, **when that registry registered the class**
(`registry.get(cls.class_identity.registry_key) is cls`, the rule `own_ambient_di` applies
today); otherwise the bag is unwired and reads its defaults, as one built before its library
loaded does now. `SettingsRegistry` stops writing `cls._registry`; it still registers every
schema, and `FrameworkSettings._registry` keeps its other job, registering a schema defined
late. The invariant of option b is written down too: it still holds, now for one global
instead of N + 1.

**Cost.** Two constructors and two lines of `SettingsRegistry`, no holder changes. A
non-raising read of the ambient (the getter raises when it is unset, and an import-time bag must
stay legal). Tests that bind a bag by building a `SettingsRegistry()` or by setting
`SomeSettings._registry` (about 20 places: `tests/core/test_settings/`,
`test_logging_configurator.py`) set the ambient instead, or pass `registry=` if option a's
parameter is taken as well. In production one system per process, so every holder reads the
registry it reads today.

**Test.** Ambient S, with S having registered `NodeSkinSettings`; `second.register_schema(NodeSkinSettings)`;
a `NodeSkin` built now reads S (`FOLD_INDENT` follows `S.set_global`). Fails today. A second
test, one case per path (CS-V4): an ambient registry that never registered the class gives an
unwired bag that reads the default and raises nothing.

## 4. What `own_ambient_di` becomes

Today ([tests/conftest.py:383-413](../../tests/conftest.py#L383)) it points the config and
context globals at the session library system, then re-binds every `LibrarySettings` class the
session registry registered, and restores all of it afterwards.

| Option | `own_ambient_di` | Around it |
|---|---|---|
| a, H1 only | unchanged. Node, graph and edge bags still read the ambient, the canvas and the farmhand tools the back-reference | the skin `graph` fixture could stop needing it for the skin's sake, but still needs it for the graph's nodes |
| a, all of 1.1 and 1.2 | the ambient part stays (nodes, graphs, edges); the class loop goes once no source builds a bare bag | `_snapshot_library_registries` and `_restore_library_registries` go with the loop; the farmhand tools must then be handed their registry too |
| b | unchanged, and its class loop covers the `FrameworkSettings` subclasses as well (1.4) | `_snapshot_library_registries` takes both base classes; `_ambient_settings_registry` restores the subclasses |
| c | the class loop goes: `set_settings_registry(registry)`, which it already does, binds every bare bag | `_snapshot_library_registries`, `_restore_library_registries` and the `prev_library` part of `_ambient_settings_registry` go; the farmhand server's `_bound_to` needs no change (it restores the ambient) |

Under every option the fixture keeps existing: the ambient globals are moved by a second system
whatever this plan decides. Whatever changes in `tests/conftest.py` lands after, or together
with, [Issue-678](https://github.com/going-haywire/haywire/issues/678)'s branch, which edits the
same fixtures.

## 5. Decisions

1. **Where a settings bag built without a registry gets one.**
   a) Its builder passes it (option a).
   b) The class back-reference, as now; one library system per process written down as an
   invariant (option b).
   c) The ambient settings registry, when it registered the class; the invariant written down
   too (option c).
   Recommended: **c**, because it makes library and framework bags follow the rule node, graph
   and edge bags already follow, removes the N back-references the tests must move, and closes
   the gap of 1.4 without touching a holder.
2. **Only if 1 a: which holders get their registry passed.**
   a) H1, the skins, as the issue names.
   b) All of 1.1.
   c) 1.1 and 1.2, so the back-reference is no longer read anywhere.
   Recommended: **b**, because H2 to H8 are cached as long as H1 and differ only in who builds
   them; c changes 13 more sites for reads that cache nothing.
3. **Only if 1 a: how a skin receives the registry.**
   a) A stamp by `SkinFactory` after it builds the skin (pattern 3).
   b) A second `BaseSkin` constructor argument (pattern 2).
   Recommended: **a**, because it leaves the constructor of every skin in other repositories
   alone.
4. **Under any option: an optional `registry` parameter on `LibrarySettings()` and
   `FrameworkSettings()`.**
   a) Yes, as node, graph and edge bags have (pattern 6).
   b) No.
   Recommended: **a** with 1 a (it needs it), **b** with 1 c (the ambient is enough, and a
   parameter no production code passes is one more way to bind a bag).
5. **The test gap of 1.4, if 1 is b.**
   a) Close it in the tests: the snapshot and `own_ambient_di` move the `FrameworkSettings`
   subclasses too.
   b) Leave it.
   Recommended: **a**, because it is the #651 failure for the canvas, minimap and log editor,
   waiting for a test order. Under 1 c it disappears on its own.

Recommended: 1 c · 2 – · 3 – · 4 b · 5 –

Decided 2026-12-26 by the owner: 1 c · 4 b (2, 3 and 5 do not apply).
