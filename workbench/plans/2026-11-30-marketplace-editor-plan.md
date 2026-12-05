# Marketplace editor: cleanup, row actions, curated-marketplace pointer

| | |
|---|---|
| Status | landed; decided 2026-11-30 (§4); slices 1–3 live-checked ([#320](https://github.com/going-haywire/haywire/pull/320#live-check), [#322](https://github.com/going-haywire/haywire/pull/322#live-check), [#324](https://github.com/going-haywire/haywire/pull/324#live-check)) |
| Landed in | slice 1 [#320](https://github.com/going-haywire/haywire/pull/320), slice 2 [#322](https://github.com/going-haywire/haywire/pull/322), slice 3 [#324](https://github.com/going-haywire/haywire/pull/324); `barn/haybale-marketplace/haybale_marketplace/editors/` |

*Decided 2026-11-30 (§4). Issue: [#318](https://github.com/going-haywire/haywire/issues/318). Done: all three slices live-checked.*
Ground: [2026-11-30-marketplace-editor-review.md](2026-11-30-marketplace-editor-review.md)
(cited below as "review"). `B` = `library_browser_editor.py`, `O` = `library_overview_editor.py`,
both in `barn/haybale-marketplace/haybale_marketplace/editors/`.

## Status

| Slice | What | State |
|---|---|---|
| 1 | Cleanup: less code, refresh reaches every view, no list rebuild on selection | live-checked ([PR #320](https://github.com/going-haywire/haywire/pull/320#live-check)) |
| 2 | Install / uninstall / enable / disable (and update) on the list rows | live-checked ([PR #322](https://github.com/going-haywire/haywire/pull/322#live-check)) |
| 3 | A pointer to the curated going-haywire marketplace at the top of the list | live-checked ([PR #324](https://github.com/going-haywire/haywire/pull/324#live-check)) |

One PR per slice, in this order. Slice 2 builds on slice 1, which removes the
selection redraw and makes the catalogue signal reach every view.

## 1. Slice 1: cleanup (decided)

Scope as decided (review, *Observations*, and the recommendation reply):

- **A1** Delete `_do_refresh` (B:263-309), `_refresh_error` and its banner (B:95, B:238,
  B:368-376), and the docstring that refers to them (B:213-222).
- **A2** Parse the project `marketplace.toml` once per `_render_list` (now B:449-459 and
  B:510-516). Look up the global file once per render and pass it to `_library_item`, instead
  of reading it per row in `_provenance_label_for` (B:687-697).
- **A3** In O, merge `_catalog_row_for` into `_row_by_dist_name` (O:268-319). Drop the
  unused `button` parameter from `install_with_safety_check`/`install_package`, together
  with the `e.sender` plumbing at O:415, O:688-695 and O:746-748. `_on_block` calls
  `MarketplaceState.block_source` instead of `state._global_path()` + `record_block_on_source`.
- **B1** After Refresh, Add source and stale-row removal, call `notify_library_changed`
  instead of `self._render_list` (B:236-239, B:257, B:719). Widen the docstring of
  `LibraryCatalogChanged` ([vocabulary.py:170](../../packages/haywire-core/src/haywire/core/signals/vocabulary.py#L170))
  to cover "the catalogue changed".
- **B2** Remove `SessionContext.active_library` from B's `@redraw_on` (B:97). The identity
  save (O:1037) then also calls `notify_library_changed`, so a renamed library shows its new
  label in the list. Before merging, a live look confirms that the scroll position now holds.
- **C1** Docs: marketplace canon and arch §4.2, §4.3 and §7 (`LibraryComponentEditor`, the
  burger menu, the REQUIRED rule, the malformed-file row); design-guide §8.4 (`is_active`,
  which `hui.list_item` does not have); the curated-marketplace page header ("Unbuilt", while
  `stable/marketplace.toml` is served with 6 rows on 2026-11-30).
- **C2** Write the E2E test that `tests/studio/test_library_overview_on_context.py` promises
  (first click opens one tab, a second library switches the same tab), or else correct its
  docstring.

Tests: the existing `tests/marketplace/`, plus one `User` test that renders B with a stub
manager and asserts on the groups (the first test that renders the list).

## 2. Slice 2: actions on the rows

### What the user sees

Trailing icon buttons on each row of the Marketplace list, after the existing status icons:

| Group | Buttons |
|---|---|
| REQUIRED | none. These are protected or have dependents; the detail view explains why. |
| ENABLED | Disable (`pause`), Uninstall (`delete`) |
| DISABLED | Enable (`resume`), Uninstall (`delete`) |
| AVAILABLE | Install (`download`) |
| any row with ↑ | the ↑ icon itself becomes the Update button (decided, 3a) |

Each button runs the verb the detail view already runs. No new flow is added:

- `enable_library` / `disable_library` are immediate;
- `confirm_uninstall` opens the uninstall stepper, which shows the impact before anything is
  removed;
- `install_with_safety_check` opens the install stepper;
- Update calls `install_package` with `build_versioned_spec(catalog_row, catalog_row.version)`.

### How (kept small)

1. **One home for the rules.** The enable, disable, uninstall and install gating now sits
   inline in O's header (O:557-751): protected origin, enabled dependents, any dependents,
   missing or disabled dependencies, OS mismatch. Extract it into a pure function in a new
   module `haybale_marketplace/library_actions.py`:

   ```python
   @dataclass(frozen=True)
   class Verb:
       allowed: bool
       block_reason: str | None   # the text O's locked buttons show today

   def library_verbs(info, manager, origin, catalog_row) -> dict[str, Verb]  # enable/disable/uninstall/install/update
   ```

   O's header renders from it (same buttons, same messages) and so do B's rows. The rule
   logic and the message texts move out of the 195-line action block into a function that
   can be unit tested; only the rendering stays behind. Today none of these rules has a test.
2. **`hui.icon_action(..., stop=True)`** in core
   ([elements.py:742](../../packages/haywire-core/src/haywire/ui/elements/elements.py#L742)):
   it binds `click.stop`, so a button press does not also select the row. This also replaces
   O's hand-rolled `_component_shortcut` (O:933-949) and B's trash button (B:675-685).
3. **Selection after an action** (decided, 2a). The verbs set `context.active_library` today
   (`_overview_actions.py:44-62`, `_overview_install_flow.py:84-90`). With one rule, "refresh
   the selection only when it is this library", the detail view behaves as now, and a row
   action does not jump the detail tab to another library.
4. After the action, `notify_library_changed` (already published by every verb) redraws the
   list. Since slice 1 that is the list's only redraw trigger apart from catalogue changes.

### Tests

- `library_verbs`: one case per rule, the cases O's buttons enforce today (protected, enabled
  dependents, any dependents, missing dependencies, OS, update available).
- A `User` test: a row's Enable calls the verb and does not select the row (use
  `find(kind=..., content=...)`, see the *user simulation* trap).
- Live check: the buttons fit the left slot at its default width; the tooltips name the verb.

### Not changed

Who may install. Both editors are classified EDIT
([test_component_access_classification.py:78](../../tests/studio/test_component_access_classification.py#L78)),
while the install and uninstall farmhands require ADMIN (`farmhands/install_tools.py:50,74`).
Row buttons keep the editor's existing tier. Whether the UI should match the farmhands is the
owner's question, outside this plan.

## 3. Slice 3: the curated marketplace pointer

### What exists already

- The curated feed is live: `https://going-haywire.github.io/marketplace/<channel>/marketplace.toml`
  for `stable`, `latest` and `edge`, with a landing page at `/marketplace/` listing the channels
  ([curated-marketplace.md §4-5](../../docs/haybale/marketplace/curated-marketplace.md)).
- **A new installation is already subscribed to `stable`.** `ensure_marketplace_config` writes
  the default global `marketplace.toml` with two `[[markets]]` entries, the Official feed and
  curated `stable` ([config.py](../../barn/haybale-marketplace/haybale_marketplace/config.py)).
  It writes only when the file is absent, so users whose file predates that default, or who
  removed the entry, are not subscribed. The UI has no way to unsubscribe or switch channel;
  that is a hand edit of the file.

So the pointer matters for exactly the users who lack the subscription. For everyone else it
would be noise.

### What the user sees

Between the header and the filter row, while no `[[markets]]` URL in the global file starts
with `CURATED_FEED_BASE`, a compact callout:

> **going-haywire curated marketplace** · Libraries proven to install and load together.
> [Subscribe] [About the channels ↗]

- **Subscribe** opens the existing Add Source flow with `CURATED_STABLE_URL` filled in and
  probed at once. The user sees what the feed offers and settles any name collisions before
  anything is written. The flow then subscribes and refreshes. One click starts it and one
  more confirms.
- **About the channels ↗** links to `https://going-haywire.github.io/marketplace/`.
- After a successful subscribe, the refresh publishes `LibraryCatalogChanged` (slice 1, B1).
  The list redraws, the callout's condition is false, and it disappears.

### Why subscribe rather than download the file

A downloaded `marketplace.toml` that is pasted or saved locally becomes a snapshot: its rows
are stamped "from pasted" (B:51-53) and never change again. New libraries and new versions
would not arrive. A subscription stores the URL, and every Refresh fetches the current file.
Add Source already accepts the URL, so subscribing costs no new code path. A download button
would add one that is worse for the user.

### How (kept small)

- `show_add_source_flow(target, *, initial_input: str | None = None, ...)` sets
  `flow.user_input`, so the input step opens pre-filled. Starting the probe at once means
  running the async `advance_from_input`. Per the stepper trap
  ([project_stepper_flows.md](../../.insights/project_stepper_flows.md)), the Subscribe click
  handler returns that coroutine and never schedules it. About 5-8 lines in
  [chrome.py:83](../../barn/haybale-marketplace/haybale_marketplace/editors/_add_source_flow/chrome.py#L83).
- `MarketplaceState.is_subscribed_to(url_prefix) -> bool` over `get_global().markets`, about
  6 lines. The UI keeps going through the state, as the glossary requires.
- The callout itself is about 15 lines in B. It uses the border-left accent the other banners
  use, with `--hw-info`, `hui.button`, and `ui.link` for the external link.

### Tests

- `is_subscribed_to`: a default file (true), the file without the curated entry (false), a
  `latest` channel (true, since any channel counts), and a malformed file (false, with no
  callout crash).
- Add Source with `initial_input`: the flow starts on the probed step (state machine, no
  browser).
- Live check: the callout shows on a global file without the curated entry; Subscribe → the
  flow → the list fills and the callout disappears.

## 4. Decisions

Answered by the owner in the task thread, 2026-11-30.

| # | Question | Decided |
|---|---|---|
| 1 | Blocked row actions: hide them, or show them greyed with the reason as a tooltip | a: hide |
| 2 | Selection after a row action: refresh it only if it is that library, or select the library acted on | a: only if it is that library |
| 3 | Update on rows: make the ↑ icon the Update button | a: yes |
| 4 | Shared `library_verbs()` used by the header and the rows, or the row rules kept separate | a: shared |
| 5 | Callout trigger: while not subscribed, with no dismiss; or plus a dismiss stored in `MarketplaceSettings`; or always shown | a: while not subscribed, no dismiss |
| 6 | Callout action: Subscribe via the pre-filled Add Source flow plus an "about" link; or the link only; or a file download | a: Subscribe + link |
