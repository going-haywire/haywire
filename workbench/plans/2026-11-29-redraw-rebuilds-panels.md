# A node's `redraw()` rebuilds the panels that show it

| | |
|---|---|
| Status | landed; decided 1a 2b 3a 4a 5a 6a (owner, 2026-11-29); issues #308, #309 |
| Landed in | [#310](https://github.com/going-haywire/haywire/pull/310), `tests/core/test_graph/test_debounce_under_a_stream.py`, `.insights/project_validation_debounce_uncapped.md` |
| Branch | `fix/redraw-rebuilds-panels` |
| Decided | owner, 2026-11-29: 1a, 2a, 3a in #304's thread |
| Follows | the audio task's step 1 (`NodesRepainted`), changed where noted |

## What happens today

- `NodeWrapper.redraw()` marks the node `NODE_REDRAW_REQUESTED`
  (`packages/haywire-core/src/haywire/core/node/node_wrapper.py:950`). It takes no node lock
  and only the validation lock, so it is safe from a library's watch thread. The batch runs
  on the event loop (`LoopScheduler` hops with `call_soon_threadsafe`). A panel redraw enters
  the tab's client context (`Slot._redraw`, `slot.py:481`).
- **The card** (`VisualLayer.on_validated` → `UINode.refresh` → `_render`) clears its slot
  and builds every port widget again, promoted settings and config ports included. The card
  needs no change: it already rebuilds on `redraw()`.
- **The panels.** `HaystackState._on_entry_validation` broadcasts `GraphDataMutated` only
  when the batch changes saved data. A batch of repaints broadcasts nothing, on purpose, so
  that typing in a panel does not rebuild it. Node Settings and Node Ports list
  `redraw_on=(SelectionMoved, GraphDataMutated, ActiveGraphMoved)`, so they never hear a
  repaint.
- **A panel redraw rebuilds the whole Properties editor**, its scroll column included
  (`PropertiesEditor._build_layout`). `PanelRedrawCoordinator` redraws the editor for any
  signal in its panels' `redraw_on`, without looking at the signal.
- **Nothing keeps the scroll position.** The state bag's docstring mentions a scroll
  position, but nothing stores one, so a rebuild most likely puts the panel back at the
  top. The browser test checks this.
- **A menu re-reads callable options when it opens** (`MenuWidget`, `basic_widgets.py:276`),
  unless it has a refresh button. A menu that depends on another field already lists the
  right choices when opened, for example Device In's Channels, which depends on the Device.
  Only the label of the current value lags until then.

## Where the audio task's plan falls short

1. **Filtering by node.** `NodesRepainted(node_ids)` broadcast across sessions needs a
   panel to redraw only when its node is in the list. The coordinator cannot do that
   today; it would need a predicate on `redraw_on`, which changes how panels register.
   That is reserved for the owner.
2. **Groups.** A redraw inside a Subgraph never reaches the haystack state: the
   Graph-node forwards only batches that change saved data (`graph_node.py:162`). The
   panel would stay stale for a node inside a Group.
3. **The panel being typed in.** Today these writes call `redraw()`:
   - a props field in `REDRAW_FIELDS`, `label` and `comment` among them, typed into in
     Node Properties;
   - haybale-core's widget nodes, which redraw on every `style` field (`font_size`,
     `max_label_width`, colours) edited in Node Settings
     (`barn/haybale-core/haybale_core/nodes/widgets/base.py:189`).

   `TextWidget` writes on every keystroke by default. If every `redraw()` rebuilt the
   panels, the field being typed in would be destroyed after the first character, and a
   number or slider would be destroyed mid-drag.

## The plan

**Who refreshes.** Each session's canvas handles it, not the haystack state. When a batch
marks this session's `EditState.active_node` `NODE_REDRAW_REQUESTED`, the canvas publishes
a **session-local** signal. It compares the wrapper object, not the id. Node Settings,
Node Ports and Node Status add the signal to `redraw_on`.

- **Finding the node:** no payload, and no filter in the coordinator, so no change to how
  panels register.
- **Every session:** every session showing the graph has its own canvas, so each session
  refreshes its own panel.
- **Groups:** a Subgraph level's canvas subscribes to its own graph's batches, so a node
  inside a Group is covered.
- **Threads:** nothing new. The publish runs on the loop, inside `on_validated`.
- **Once per level:** a level can show a patch and a stage canvas. The first canvas the
  level mounts publishes, the same rule as for the compatibility summary
  (`graph_editor.py:1177`). It publishes whether or not it draws that node. "The patch
  canvas" would be wrong: a level restored to its stage view mounts the stage first.
- **Narrow:** only `NODE_REDRAW_REQUESTED` triggers it. A move (`NODE_MOVED`) or a port
  reorder does not, so dragging the selected node does not rebuild the panel.

**The panel being typed in.** See decision 2.

**Scroll position.** See decision 4.

**Known costs:**
- **Connecting an edge to the selected node rebuilds the Properties editor twice.**
  `add_edge_wrapper` links the edge (`base.py:797`). Linking marks both endpoints
  `NODE_REDRAW_REQUESTED` (`edge_wrapper.py:439`). Then the edge is marked `EDGE_ADDED`.
  All of this lands in one batch:
  - the haystack state broadcasts `GraphDataMutated` for the `EDGE_ADDED`, which happens
    today;
  - the canvas sends the new signal for the selected endpoint.

  Skipping one of the two would tie the canvas to the haystack state's rule for when it
  broadcasts. Coalescing the editor's redraw requests within one loop turn removes it
  (decision 5).
- **Warnings that change all the time.** `replace_warnings` redraws only when the warnings
  differ (`node_wrapper.py:934`; `NodeWarning` is a frozen dataclass). Setting the same
  warning every frame therefore costs nothing.
  - A warning that flaps, or whose text carries a counter, marks the node at each change.
  - Each mark restarts the graph's 50 ms debounce, and nothing caps the wait
    (`validation.py:283`). Marks closer than 50 ms apart therefore postpone the batch until
    they stop. That is what the code says; I have not measured it. It is not caused by
    this PR (decision 6).
  - Slower changes, about once a second, rebuild the card and, while the node is selected,
    its Properties editor at that rate.

  The docs will say that a warning is for a condition that lasts, and that per-frame news
  goes in a value the card binds to (a status port, as `set_status` in haybale-audio does,
  or a progress field), which updates in place.
- A redraw while the user has a menu open in the panel closes the menu.

**Tests.**
- Unit tests on the canvas's handler, each on its own:
  - a redraw of the active node publishes once;
  - a redraw of another node publishes nothing;
  - a level with a patch and a stage canvas publishes once;
  - a move publishes nothing;
  - a value edit publishes nothing;
  - a redraw requested from a thread publishes on the loop;
  - a node inside a Subgraph publishes.
- **The card and promoted settings**, which the brief also asks for: after `redraw()`, a
  promoted config menu on the card and a port's menu on the card both show the new
  choices. These pin behaviour that works today.
- **The panel:** a user-simulation test where a menu built from a list shows new choices
  after `redraw()`, with Node Settings open.
- **The guard:**
  - typing in `label` and in a widget node's `font_size` does not rebuild the panel;
  - a browser test: the field keeps its focus and the text typed so far.
- **Scroll**, under decision 4a: a browser test for the scroll position after a rebuild.

**Docs.**
- The node canon and the setting canon say what `redraw()` now refreshes.
- The widget canon (`docs/components/widgets/widget-canon.md`) gives the author's rule:
  "read your state when you are built; your node redraws you when that state changes".
- The panels page lists the new signal for a panel that shows a node.

**Live check.** A Device-style menu whose choices change while its node's settings panel is
open, once the tests pass.

## Decisions

1. **The signal:** a) `ActiveNodeRedrawn`, session-local, in haybale-graph-editor beside
   `GraphNoticesChanged`; b) `NodesRepainted`, cross-session, with a node filter in the
   panel machinery; c) another name. Recommended: a.
2. **The guard:** a) defer the rebuild while a text field in the Properties editor has
   focus or a pointer is held in it; b) skip the rebuild in the session that wrote to the
   node in the same batch; c) none. Recommended: b.
   - **a)** has a flaw: clicking the canvas does not move the browser's focus
     (`.insights/project_canvas_focus_not_browser_focus.md`), so a deferred rebuild can
     wait until the user clicks another field or changes the selection. It also misses a
     colour picker's popup, which most likely opens outside the panel.
   - **b)** records the nodes the session's level route wrote since the last batch.
     That is a small private record on `EditRoute`; the panel's `active_route` and the
     canvas's route must be the same object, which I still have to confirm. It does not
     cover a library change arriving while the user is typing (a separate batch): the
     field loses its focus, and a field that saves on Enter loses the text typed so far.
     This is rare, since libraries redraw only when their state changes.
3. **An issue:** a) open one with the plan and link it from the PR; b) none.
   Recommended: a.
4. **Scroll position:** a) keep it across a rebuild in this PR: the Properties editor
   stores its content's scroll position in its state bag and restores it; b) a follow-up
   issue. Recommended: a. Library redraws make rebuilds far more frequent, and today
   every structure edit already resets the scroll.
5. **Double rebuild on an edge connect:** a) the Properties editor coalesces the redraw
   requests that arrive in one loop turn into one rebuild; b) accept it. Recommended: a.
   It is small, it stays in the Properties editor, and it also covers any other pair of
   signals that arrive together.
   - **How:** in `PanelRedrawCoordinator`, the one place that turns panel signals into a
     host redraw. The first signal schedules one redraw through the existing
     `LoopScheduler` (`schedule(0, …)`), and later signals see it pending and add
     nothing. With no loop running, the scheduler runs the redraw inline, so plain tests
     keep their synchronous behaviour. `cleanup()` cancels a pending redraw.
   - **Size:** about 20 lines in one file, plus an optional `scheduler=` argument so a
     test can hold the redraw back. The Properties editor and the panels do not change.
6. **The debounce with no cap** (found while reviewing, not caused by this PR): a) I write
   a test that shows it, then open an issue and add an `.insights/` entry if it holds;
   b) leave it. Recommended: a.

## As built

- **2b, any user's edit.** The guard is per batch, not per session:
  `ValidationResult.edited_nodes` lists every node a user edited a value of in the batch
  (`NODE_VALUE_CHANGED`, kept when a redraw outranks it). Such a node rebuilds the card
  only, in every session. Recording writes per session on `EditRoute` would need clearing
  at every batch and misses a Group inset's routes. The cost is the same as described: a
  library change landing in the same 50 ms batch as anyone's edit of that node waits for
  the next redraw.
- **4a, no stored scroll.** The coordinator calls `PropertiesEditor._redraw_panels`,
  which rebuilds the toolbar and the panels inside the layout already drawn. The scroll
  container survives, so the browser keeps its scroll. Measured: a full redraw put
  `scrollTop` from 240 back to 0. This also applies to a selection change.
- **5a** as planned: `PanelRedrawCoordinator(scheduler=...)`, `LoopScheduler` by default.
- **6a:** `tests/core/test_graph/test_debounce_under_a_stream.py` (strict xfail, #309) and
  `.insights/project_validation_debounce_uncapped.md`.
