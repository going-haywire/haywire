# Marketplace editor review: how it is rendered (2026-11-30)

| | |
|---|---|
| Status | landed; findings, followed by [the plan](2026-11-30-marketplace-editor-plan.md) for [#318](https://github.com/going-haywire/haywire/issues/318) |
| Landed in | this note [#319](https://github.com/going-haywire/haywire/pull/319); the follow-up [#320](https://github.com/going-haywire/haywire/pull/320), [#322](https://github.com/going-haywire/haywire/pull/322), [#324](https://github.com/going-haywire/haywire/pull/324) |

Findings note ahead of the owner's planned changes and additions to the marketplace
editor. No code was changed. Read from source at `5a1383c79` (master). Everything below
was read in the code. Points under *Observations* that depend on browser behaviour are
inferred from the code and were not checked in a live studio.

Abbreviations: `B` = [library_browser_editor.py](../../barn/haybale-marketplace/haybale_marketplace/editors/library_browser_editor.py),
`O` = [library_overview_editor.py](../../barn/haybale-marketplace/haybale_marketplace/editors/library_overview_editor.py).

Docs read first: [marketplace-canon](../../docs/haybale/marketplace/marketplace-canon.md),
[haybale-marketplace-arch](../../docs/haybale/marketplace/haybale-marketplace-arch.md),
[editor-canon](../../docs/components/editors/editor-canon.md), [design-guide](../../docs/reference/design-guide.md),
[.insights/INDEX.md](../../.insights/INDEX.md).

## 1. The editors and how they plug into the studio

"The marketplace editor" is two registered editors plus helper modules. None of the helpers
is registered.

| Piece | Registration | Slot / opens | Role |
|---|---|---|---|
| `LibraryBrowserEditor` | `@editor(label="Marketplace", default_slot=ACTION, order=30)` [B:66](../../barn/haybale-marketplace/haybale_marketplace/editors/library_browser_editor.py#L66) | ACTION (left icon slot), `opens` default = REQUIRED | Searchable, grouped library list. Selecting a row sets `context.active_library` and reveals the overview. |
| `LibraryOverviewEditor` | `@editor(label="Library Detail", default_slot=EDIT, opens=ON_CONTEXT)` [O:203](../../barn/haybale-marketplace/haybale_marketplace/editors/library_overview_editor.py#L203) | EDIT (main tabbed slot), one tab on demand, closeable | One library: header, actions, metadata, component tabs or a remote OVERVIEW. |
| `ComponentDocsEditor` (in **haybale-studio**) | [component_docs_editor.py:42](../../barn/haybale-studio/haybale_studio/editors/component_docs_editor.py#L42) | CONTEXT | Follows `active_component`, which the overview's component rows set. Not part of this package. |
| Helpers | `editors/_overview_actions.py`, `_overview_install_flow.py`, `_overview_edit_dialog.py`, and the four stepper subpackages `_add_source_flow/`, `_install_flow/`, `_refresh_flow/`, `_uninstall_flow/` | Popups | The verbs (see §2.4). |

Framework plumbing:

- `@editor` validates `default_slot`/`opens` and attaches an `EditorIdentity`:
  [decorator.py:23](../../packages/haywire-core/src/haywire/ui/editor/decorator.py#L23).
  `OpenBehavior` semantics (REQUIRED / ON_CONTEXT / ON_PAYLOAD):
  [identity.py:43](../../packages/haywire-core/src/haywire/ui/editor/identity.py#L43).
- `BaseEditor`: `draw()` is the only abstract method. Also `on_focus`, `on_blur`,
  `draw_tab`, `cleanup`: [base.py:20](../../packages/haywire-core/src/haywire/ui/editor/base.py#L20).
  Neither marketplace editor overrides anything except `draw`.
- `EditorWrapper.redraw()` clears the container and calls `draw()` again:
  [wrapper.py:230](../../packages/haywire-core/src/haywire/ui/editor/wrapper.py#L230).
  `@redraw_on` / `@react_on`: [handlers.py:107](../../packages/haywire-core/src/haywire/core/session/handlers.py#L107).
- The session state both editors share: `SessionContext.active_library: LibraryInfo | None`
  and `active_component: str | None`, both `signal_field`s, so assigning to them publishes:
  [context.py:54](../../packages/haywire-core/src/haywire/core/session/context.py#L54).
- `LibraryCatalogChanged` is `cross_session=True`, so every peer session redraws too:
  [vocabulary.py:170](../../packages/haywire-core/src/haywire/core/signals/vocabulary.py#L170).
- Data reaches the editors through two `AppState`s in `context.app_data`:
  - `MarketplaceState` (catalogue: global and project `marketplace.toml`, refresh, overview fetch):
    [marketplace_state.py:38](../../barn/haybale-marketplace/haybale_marketplace/states/marketplace_state.py#L38).
  - `LibraryManagerState.manager` (the `LibraryManager`: install, uninstall, enable, dependents):
    [library_manager_state.py:24](../../barn/haybale-marketplace/haybale_marketplace/states/library_manager_state.py#L24).
  The component tabs read the core registries through `context.app.library_service`
  ([O:440-459](../../barn/haybale-marketplace/haybale_marketplace/editors/library_overview_editor.py#L440)).

## 2. Render structure

### 2.1 Library Browser (ACTION slot)

`draw` → `_build_ui` [B:102-152](../../barn/haybale-marketplace/haybale_marketplace/editors/library_browser_editor.py#L102):

1. **Header** `hui.slot_header("Marketplace")` with three inline `hui.icon_action`s:
   Refresh, Add source…, Edit marketplace file… [B:112-127](../../barn/haybale-marketplace/haybale_marketplace/editors/library_browser_editor.py#L112).
2. **Filter row**: "Show:" plus four colour toggles (required/enabled/disabled/available)
   and a search toggle. They are hand-built `ui.button` + `ui.icon` with Quasar `color=`
   props [B:174-203](../../barn/haybale-marketplace/haybale_marketplace/editors/library_browser_editor.py#L174).
   The search field appears only while the search toggle is on. Hiding it clears the query
   [B:154-211](../../barn/haybale-marketplace/haybale_marketplace/editors/library_browser_editor.py#L154).
3. **List**: `ui.scroll_area` → `_list_container`, filled by `_render_list`
   [B:360-610](../../barn/haybale-marketplace/haybale_marketplace/editors/library_browser_editor.py#L360):
   - a danger banner for `_refresh_error`, and a warning banner when the last
     `RefreshReport` has unavailable URLs (info button → modal listing them);
   - `manager.list_installed()` is grouped as **REQUIRED** (enabled, and either
     `LibraryOrigin.is_protected` or some installed dependents), **ENABLED**, **DISABLED**;
   - **AVAILABLE** = the project `[[caches]]` plus `[[heaps]]` not installed, each wrapped
     through `manager.entry_for_haybale` so every row is a `LibraryInfo`
     [B:537-563](../../barn/haybale-marketplace/haybale_marketplace/editors/library_browser_editor.py#L537);
   - update and downgrade detection compares cache versions with installed versions
     [B:523-535](../../barn/haybale-marketplace/haybale_marketplace/editors/library_browser_editor.py#L523).
4. **Row** `_library_item` → `hui.list_item(label, sublabel, dot_color, on_click)`. The
   sublabel holds provenance ("from host" / "via host", [B:38](../../barn/haybale-marketplace/haybale_marketplace/editors/library_browser_editor.py#L38)),
   the version and "(stale)". Trailing icons, in order: deprecated, update ↑ or downgrade ↓,
   then a stale dot plus a trash button that removes the row from the cache
   [B:612-685](../../barn/haybale-marketplace/haybale_marketplace/editors/library_browser_editor.py#L612).
5. **Select** sets `active_library`, clears `active_component` and publishes
   `Reveal(editor=LibraryOverviewEditor)` [B:721-731](../../barn/haybale-marketplace/haybale_marketplace/editors/library_browser_editor.py#L721).

### 2.2 Library Detail (EDIT slot)

`draw` → `_rebuild` creates a fixed column (`_fixed`) and a scrolling column (`_scroll`). With
no library it shows an empty state [O:246-326](../../barn/haybale-marketplace/haybale_marketplace/editors/library_overview_editor.py#L246).
`_render_center` [O:425-866](../../barn/haybale-marketplace/haybale_marketplace/editors/library_overview_editor.py#L425):

- **Header** (fixed): `text-2xl` title, plus an external link when `homepage_url` is set.
  Then `v{version}`, the distribution name, and tags for "vX available" and "deprecated".
  Then a badge row for installed libraries: `InstallType` (blue-grey) and `LibraryOrigin`
  (purple) [O:513-554](../../barn/haybale-marketplace/haybale_marketplace/editors/library_overview_editor.py#L513).
- **Action buttons** (right) [O:557-751](../../barn/haybale-marketplace/haybale_marketplace/editors/library_overview_editor.py#L557):
  - Installed: Enable or Disable, blocked by dependents or protection through `_action_button`
    (a locked button that opens an info modal, [O:332](../../barn/haybale-marketplace/haybale_marketplace/editors/library_overview_editor.py#L332)).
  - `PROJECT_LOCAL` → **Edit** (identity dialog).
  - Otherwise, unless protected: **Update** (when the catalogue is newer) or **Uninstall**,
    plus a ▾ `ui.menu` with "Install specific version…" and "Uninstall permanently".
  - Not installed: **Install**, blocked by missing or disabled dependencies or by an OS mismatch.
- **Deprecation banner** with a successor "Install X" button when the successor is in the
  catalogue [O:381-419](../../barn/haybale-marketplace/haybale_marketplace/editors/library_overview_editor.py#L381).
- **Metadata**: description, authors, links (Source / Docs / Issues / Examples via
  `collect_overview_links` [O:162](../../barn/haybale-marketplace/haybale_marketplace/editors/library_overview_editor.py#L162),
  and Notes opening locally in CodeEditor [O:355](../../barn/haybale-marketplace/haybale_marketplace/editors/library_overview_editor.py#L355)),
  then tags [O:755-792](../../barn/haybale-marketplace/haybale_marketplace/editors/library_overview_editor.py#L755).
- **Tabs** (installed only): Overview, plus one tab per component kind with a count above 0
  (13 kinds, counted by registry-key prefix `lib_id:kind:`) [O:795-825](../../barn/haybale-marketplace/haybale_marketplace/editors/library_overview_editor.py#L795).
  The panels are in `_scroll`, and each panel is wrapped in its own `scroll_area`
  [O:828-852](../../barn/haybale-marketplace/haybale_marketplace/editors/library_overview_editor.py#L828), [O:872](../../barn/haybale-marketplace/haybale_marketplace/editors/library_overview_editor.py#L872).
  - The Overview tab renders the local `OVERVIEW.md` [O:951](../../barn/haybale-marketplace/haybale_marketplace/editors/library_overview_editor.py#L951).
  - Each component row sets `active_component` and carries two shortcuts, Open docs and
    Open source, both `click.stop` [O:886-949](../../barn/haybale-marketplace/haybale_marketplace/editors/library_overview_editor.py#L886).
- **Not installed**: a spinner, then `MarketplaceState.fetch_overview(row)`, which runs
  through `background_tasks.create` and renders the markdown or a "View source" link
  [O:854-866](../../barn/haybale-marketplace/haybale_marketplace/editors/library_overview_editor.py#L854), [O:1043](../../barn/haybale-marketplace/haybale_marketplace/editors/library_overview_editor.py#L1043).

### 2.3 Data sources

| Data | Source | Read by |
|---|---|---|
| Installed libraries, enabled state | `manager.list_installed()` → `LibraryInfo` (`.row` is a `Haybale` read from `haybale.toml`, `.installed`, `.enabled`, `.install_type`) | B:416, `reload_installed` |
| Catalogue (AVAILABLE, update versions) | `<workspace>/.haywire/marketplace.toml` `[[caches]]`/`[[heaps]]`. **B parses the file directly** with `parse_project_marketplace`, twice per render (B:454, B:516). **O goes through** `MarketplaceState.get_project_haybales()` (O:292, O:315). | both |
| Subscriptions, provenance | global `~/.haywire/db/haybale_marketplace/marketplace.toml` via `MarketplaceState.get_global()`, **called once per row** (B:694) | B |
| Last refresh outcome | `MarketplaceState.last_report` | B:335 |
| Required / dependents | `compute_library_origin` ([library_origin.py](../../barn/haybale-marketplace/haybale_marketplace/library_origin.py)) + `manager.get_installed_dependents` / `get_missing_dependencies*` | B:464, O:551-576, O:727 |
| Components | core registries via `app.library_service` | O:447-459 |
| Remote overview | `MarketplaceState.fetch_overview` (shared doc cache) | O:1054 |

### 2.4 Events and actions

| Action | Entry | Mechanism | Afterwards |
|---|---|---|---|
| Refresh | B:213 | `show_refresh_flow` stepper (fetch → resolve → apply, only apply writes) | `_after_refresh_flow` re-renders **only B's list**. No signal. |
| Add source | B:241 | `show_add_source_flow` stepper ([chrome.py:83](../../barn/haybale-marketplace/haybale_marketplace/editors/_add_source_flow/chrome.py#L83)) | same |
| Edit marketplace file | B:311 | publishes `RevealSource(binding_id=path)` → CodeEditor | user presses Refresh |
| Remove stale row | B:699 | `state.remove_stale_haybale` | re-renders B's list |
| Enable / Disable | [_overview_actions.py:44-62](../../barn/haybale-marketplace/haybale_marketplace/editors/_overview_actions.py#L44) | `manager.registry.enable/disable_library` | sets `active_library`, publishes `LibraryCatalogChanged` |
| Install / Update / Version | [_overview_install_flow.py:33-207](../../barn/haybale-marketplace/haybale_marketplace/editors/_overview_install_flow.py#L33) | `show_install_flow` stepper (selected → checked dry-run → installing → done), with a "block from source" side exit | on success, `active_library` = the newly installed library; `LibraryCatalogChanged` |
| Uninstall | [_overview_actions.py:66](../../barn/haybale-marketplace/haybale_marketplace/editors/_overview_actions.py#L66) | `show_uninstall_flow` stepper (impact via [uninstall_impact.py](../../barn/haybale-marketplace/haybale_marketplace/uninstall_impact.py)) | `active_library=None` on success; `LibraryCatalogChanged` |
| Edit identity (project-local) | O:638 → [_overview_edit_dialog.py:104](../../barn/haybale-marketplace/haybale_marketplace/editors/_overview_edit_dialog.py#L104) | `Popup` form, writes `haybale.toml` via `manager.update_library_identity` | `active_library = reload_installed(...)` |
| Deprecation successor | O:411 | `install_with_safety_check(successor_row)` | as Install |
| Notes / Docs / Source | O:374, O:920-931 | `open_file_in_studio`, `open_component_docs/source` (haybale-studio) | navigation |
| Farmhand verbs | `farmhands/install_tools.py:58,82` | `ctx.broadcast(LibraryCatalogChanged())` | both editors redraw in every session |

### 2.5 Refresh and reactivity

- Both editors carry the same `@redraw_on(SessionContext.active_library, LibraryCatalogChanged)`
  with an empty body (B:97, O:233). Every selection and every catalogue change **rebuilds
  each editor completely** (`wrapper.redraw()` → clear → `draw`).
- Inside B, filter, search and refresh changes call `_render_list` and rebuild only the list
  (B:185, B:211, B:239). Filter, search and error state live on the instance (B:81-95) and
  survive a redraw, but not a new session or a hot reload.
- Data is read on each render, never cached: there is no store and no subscription to file
  changes. Every render of B runs `list_installed()`, two parses of the project file, one
  global parse per row and `get_installed_dependents` per enabled library.

### 2.6 Styling against the design guide

Conforms: `hui.slot_header`/`icon_action` in the header, `hui.list_item`, `section_label`,
`empty_state`, `hui.tag`, `hui.hint`, `dialog_card`. The banners use `--hw-danger`/`--hw-warning`
tokens. `text-2xl` is the sanctioned Display tier exactly for this title
([design-guide §3.1](../../docs/reference/design-guide.md)). Panels own their scroll (§1.4).

Deviations (candidates for any visual work):

| Where | What | Rule |
|---|---|---|
| B:681 | trash icon `color=red` | §1.2 no hardcoded colours, §2.6. (The stale dot `bg-red-500` at B:672 is the same pattern `hui.list_item` uses for its own dot, which §8.4 allows.) |
| B:637 | the selected library is not highlighted. **`hui.list_item` has no `is_active` parameter** ([elements.py:237](../../packages/haywire-core/src/haywire/ui/elements/elements.py#L237)), although design-guide §8.4 documents one, so the guide has drifted from the helper | §8.4 |
| B:174-197 | hand-rolled toggle buttons with Quasar named colours. `hui.toolbar_button` is **not** a drop-in replacement: it is the 40 px shell toolbar button | §1.5 |
| O:343-353, O:657, O:697, O:705 | raw `ui.button(...).props("color=…")`, including `color=positive`/`negative` | §8.8a ("never use Quasar `color=`"), §2.6 ("do not use `color=positive`") |
| O:706-724 | `ui.menu` + `ui.menu_item` for the ▾ menu | §8.8b/8.8c (`hui.menu_row`, `hui.dropdown`) |
| O:811 | `ui.tabs(...).classes("hw-tabs")` instead of `hui.tabs` | §8.16 |
| B:368-404 vs O:402-405 | the border-left banner pattern is copied in two places (with a comment about the missing `--hw-warning-bg` token) | §1.5: a `hui` banner is due |
| O:947 | `_component_shortcut` re-implements `hui.icon_action` to get `click.stop` | §1.5 |

## 3. Tests

There is **no render-level test of either editor** (no NiceGUI `User` test of `_render_list` or
`_render_center`). Coverage is of pure functions and flow state machines:

| Test | Covers |
|---|---|
| [tests/studio/test_library_overview_on_context.py](../../tests/studio/test_library_overview_on_context.py) | only that the overview declares `ON_CONTEXT`. Its docstring promises an E2E test of the first and second click, which the file does not contain. |
| [tests/test_library_browser_provenance.py](../../tests/test_library_browser_provenance.py) | `derive_provenance_label` (4) |
| [tests/test_library_browser_os_gating.py](../../tests/test_library_browser_os_gating.py) | `should_block_install_for_os` (4) |
| [tests/marketplace/test_deprecation_ui.py](../../tests/marketplace/test_deprecation_ui.py) | `deprecation_message`, `_row_by_dist_name` (10) |
| [tests/marketplace/test_notes_click_target.py](../../tests/marketplace/test_notes_click_target.py) | `_notes_click_target` (4) |
| [tests/marketplace/test_overview_links.py](../../tests/marketplace/test_overview_links.py) | `collect_overview_links` (5) |
| [tests/marketplace/test_required_badge_uses_origin.py](../../tests/marketplace/test_required_badge_uses_origin.py), [test_library_origin.py](../../tests/marketplace/test_library_origin.py) | REQUIRED set / `LibraryOrigin` (3 + 16) |
| [test_install_flow.py](../../tests/marketplace/test_install_flow.py) (31), [test_uninstall_flow.py](../../tests/marketplace/test_uninstall_flow.py) (12), [test_add_source_flow.py](../../tests/marketplace/test_add_source_flow.py) (17), [tests/test_refresh_flow_ui.py](../../tests/test_refresh_flow_ui.py) | stepper state machines: only the last step writes; framework conflicts block |
| [test_uninstall_impact.py](../../tests/marketplace/test_uninstall_impact.py), [test_overview_edit_dialog_linked_libraries.py](../../tests/marketplace/test_overview_edit_dialog_linked_libraries.py), [test_update_identity_quoting.py](../../tests/marketplace/test_update_identity_quoting.py), [test_identity_matches.py](../../tests/marketplace/test_identity_matches.py), [test_library_info_row.py](../../tests/marketplace/test_library_info_row.py) | helpers behind the dialogs |
| [test_fetch_overview_cached.py](../../tests/marketplace/test_fetch_overview_cached.py), [test_component_drilldown.py](../../tests/marketplace/test_component_drilldown.py) | overview fetch, farmhand docs drill |
| [tests/studio/test_component_access_classification.py:82](../../tests/studio/test_component_access_classification.py#L82) | both editors appear in the access-tier tables (a new editor must be added there) |
| [tests/ui/test_label_hierarchy.py](../../tests/ui/test_label_hierarchy.py) | source scan: no hand-styled headings or hints (applies to any edit here) |

## 4. Extension points, constraints, traps

### Where changes go

- **A new browser row affordance or badge**: `_library_item` (B:612). Its data is computed
  in `_render_list` and passed as arguments (`has_update`, `downgrade_to`). Follow that rather
  than reading state inside the row.
- **A new group or filter**: `_render_list` (B:484-607) plus `_make_toggle`. The arch doc's
  filter table ([arch §4.3](../../docs/haybale/marketplace/haybale-marketplace-arch.md)) must
  follow.
- **A new header action on the overview**: the action block (O:557-751). Gate it with
  `_action_button(block_reason=…)`.
- **A new section or tab**: `_render_center`. A new component kind needs a `TabConfig`
  (O:103-115) and the registry list (O:447-459, O:833-847).
- **A new multi-step verb**: a new `_<verb>_flow/` package (`_state.py` without NiceGUI,
  `chrome.py`, `panels.py`, `copy.py`) on `haywire.ui.components.stepper`. The operation must
  be split into plan and apply in the pipeline first
  ([.insights/project_stepper_flows.md](../../.insights/project_stepper_flows.md)).
- **A new editor** (for example a third view): `@editor` in `editors/`. Classify it in
  `test_component_access_classification.py`. Reach it with `Reveal(editor=…)`; navigate to
  editors of other libraries with `Reveal*` signals, not imports.
- **Cross-editor state**: `SessionContext.active_library`/`active_component`. Signal changes
  with `LibraryCatalogChanged` (via `notify_library_changed`, [_overview_actions.py:21](../../barn/haybale-marketplace/haybale_marketplace/editors/_overview_actions.py#L21)).
- **Settings**: `MarketplaceSettings` ([marketplace_settings.py:26](../../barn/haybale-marketplace/haybale_marketplace/settings/marketplace_settings.py#L26)),
  with its panel in `panels/`.

### Constraints

- The dependency direction is one way: haybale-marketplace may import haybale-studio
  (it does, lazily: O:375, O:920), never the reverse
  ([canon pitfalls](../../docs/haybale/marketplace/marketplace-canon.md),
  [.insights/project_app_library_dependency_direction.md](../../.insights/project_app_library_dependency_direction.md)).
- The UI goes through `MarketplaceState`, never `haywire.core.marketstall` directly (glossary,
  *MarketplaceState*). **B breaks this** at B:452 and B:514, and `_overview_install_flow`
  calls `state._global_path()` and `record_block_on_source` (lines 54-75).
- Enable/disable persistence belongs to the core `LibraryRegistry`; the plugin persists nothing.
- No relative imports under `barn/`
  ([.insights/feedback_no_relative_imports_in_barn.md](../../.insights/feedback_no_relative_imports_in_barn.md)).
- Editor modules import state classes, so `states/` must be scanned before `editors/` (canon pitfalls).
- Python changes follow [coding-standards](../../docs/reference/coding-standards.md).

### Known traps that apply here

- **Async handlers / redraw-in-handler**: a handler that redraws its own container deletes its
  slot mid-flight. Capture `ui.context.client` first; click handlers *return* the coroutine
  ([feedback_nicegui_async.md](../../.insights/feedback_nicegui_async.md),
  [project_stepper_flows.md](../../.insights/project_stepper_flows.md)). This matters because
  every action here ends in a full redraw of both editors.
- Dialogs: `hui.dialog_card()`, not `.style()` colours
  ([feedback_nicegui_dialog_theming.md](../../.insights/feedback_nicegui_dialog_theming.md)).
- `ui.input` emits `update:value`. B:169 listens to `update:model-value` and works because it
  is the Quasar component event; check before copying it
  ([project_nicegui_input_update_value_event.md](../../.insights/project_nicegui_input_update_value_event.md)).
- Menus: an inline-level leaf stretches a flyout; use `hui.menu_row`
  ([feedback_quasar_menu_width_inline_leaves.md](../../.insights/feedback_quasar_menu_width_inline_leaves.md)).
- `ui.select`/`ui.input` move `data-*` attributes to the native element
  ([feedback_quasar_field_moves_attributes.md](../../.insights/feedback_quasar_field_moves_attributes.md)).
- Tests: `user.find(..., kind=)` is silently ignored
  ([feedback_nicegui_user_simulation_find.md](../../.insights/feedback_nicegui_user_simulation_find.md)).
  Barn module reloads leave stale imports
  ([feedback_barn_module_reload_test_trap.md](../../.insights/feedback_barn_module_reload_test_trap.md)).
  Never call `create_test_injector()` directly.
- `linked_libraries` takes module names, not ids
  ([project_library_dependencies_use_package_names.md](../../.insights/project_library_dependencies_use_package_names.md)).
- Stale versions after install: site-packages, pyproject and uv.lock disagree
  ([project_stale_version_diagnosis.md](../../.insights/project_stale_version_diagnosis.md)).

### Observations (no action taken)

1. **Docs have drifted from the code.**
   - Canon and arch list a `LibraryComponentEditor` (CONTEXT) that no longer exists. The
     component view is haybale-studio's `ComponentDocsEditor`.
   - The canon says "Burger menu: Refresh, Add Source…, Edit File…", but these are now three
     inline icons (B:109-127).
   - The arch REQUIRED rule omits `LibraryOrigin.is_protected` (B:464-480).
   - The arch §7 table still names `MalformedGlobalMarketplaceError`, and says B "refuses to
     render the catalog" when the file is malformed, which is not what `_render_list` does.
2. **Refresh does not reach other editors.** The Refresh and Add-source flows re-render only
   B's own list (B:236-239) and publish no `LibraryCatalogChanged`. An open overview of an
   AVAILABLE library, and peer sessions, keep the old catalogue until something else redraws
   them. The farmhand refresh path does broadcast.
3. **Full rebuild on every click** (inferred, not checked live). B redraws on `active_library`,
   so selecting a row rebuilds B's whole list, and the scroll position and focus probably
   reset. O resets to the Overview tab after each enable or disable.
4. **Render cost.** Each render of B parses the project file twice and the global file once
   per row (B:454, B:516, B:694). This is cheap now but grows with catalogue size.
5. **No selected-row highlight** in B (see §2.6). `hui.list_item` cannot express one yet.
6. **Dead code in B.** `_do_refresh` (B:263-309) has no caller left: the Add-source flow owns
   its refresh. `_refresh_error` is set only there, so the danger banner (B:368-376) can never
   show. The refresh flow handles a malformed global file itself
   (`test_malformed_global_file_stays_on_step_and_flags_repair`).
7. **Duplicates and leftovers in O.**
   - `_catalog_row_for` and `_row_by_dist_name` have the same body (O:268-319).
   - `install_with_safety_check`/`install_package` take a `button` argument that their
     docstrings call unused ([_overview_install_flow.py:48](../../barn/haybale-marketplace/haybale_marketplace/editors/_overview_install_flow.py#L48), :121).
   - `_on_block` reaches `state._global_path()` and `record_block_on_source`, which repeats
     `MarketplaceState.block_source` ([marketplace_state.py:221](../../barn/haybale-marketplace/haybale_marketplace/states/marketplace_state.py#L221)).
8. **Test gap**: no rendering test for either editor. The `on_context` E2E test is promised
   in a docstring and is missing.

## Next

The owner names the changes and additions; this note then becomes a plan
(`workbench/plans/<date>-marketplace-editor-<topic>.md`) and, on their word, an issue.
