# Canvas node search: its own popup and shortcut

| | |
|---|---|
| Status | decided 2026-12-11 (Q1 d · Q2–Q4 a · Q5 a · Q6–Q9 a; ranking → #489); live-checked 2026-12-12 ([#490, *Live check*](https://github.com/going-haywire/haywire/pull/490)) |
| Issue | [#488](https://github.com/going-haywire/haywire/issues/488), branch `feat/canvas-search-shortcut` |

## Today

- Right-click on empty canvas opens the `GraphContext` surface
  ([graph_context.py](../../barn/haybale-graph-editor/haybale_graph_editor/surfaces/graph_context.py)):
  `GraphToolBar` (Paste, Focus, Trim, New Node…, "…") over `GraphContextBody`, whose one panel
  `CreateNodeMenuPanel` draws `NodeMenuBuilder.create_node_menu(show_search=True)`: a search
  field, a "+" button with the category tree as a flyout, and the results list.
- `SessionContextMenuProvider` holds the gesture (`_OpenMenuContext`: canvas position, pending
  connection); `create_node_at_click` sends `NodeCreateRequestEvent` and `_try_auto_wire`
  (`visual_layer.py`) wires the new node to a dragged wire.
- A right-click during an active edge drag pauses the drag; closing the menu without using the
  connection resumes it (`SyncEdgeConnectResumeEvent`).
- `matches_query` (`haywire/core/node/info.py`) matches the whole query as one substring, so
  "image event" and "event image" differ. The New Node wizard uses it too.

## Decided

| # | Decision |
|---|---|
| Q1 | Key **`Shift+A`**. |
| Q2 | `SearchNodes(EditorCommand)` in haybale-graph-editor, `command_id = "search_nodes"`, label "Search Nodes", `requires = EDIT`; the graph editor accepts it in level mode `EDIT` only (the default). |
| Q3 | Round trip through the canvas: `@react_on(SearchNodes)` → sync request to the canvas → the canvas answers with a node-search event carrying screen and canvas position and, during an edge drag, the pending connection (pausing the drag) → `provider.on_node_search(...)`. |
| Q4 | New surface `NodeSearch` (`id="node-search"`, provides `GraphActions`) with one `NodeSearchPanel`, opened by `SessionContextMenuProvider` through the existing popup path and `_OpenMenuContext`. |
| Q5 | Field and results only: ↑/↓ move the highlight, Enter creates the highlighted node (the first by default), Esc closes; an empty field shows a hint. Recent nodes: a later follow-up. |
| Q6 | Opens at the pointer when it is inside the canvas viewport, else at the viewport's centre (keyboard Paste's rule); the node goes to that canvas point. |
| Q7 | Toolbar gets a search icon, tooltip "Search Nodes (Shift+A)" (`command=SearchNodes`); it closes the menu and opens the search popup at the same point, handing over the pending connection. The body shows the category tree directly as submenu rows; the search field leaves the menu. |
| Q8 | `Shift+A` during an edge drag pauses it and opens search; picking a node wires it; Esc or close resumes the drag. |
| Q9 | Double-click on empty canvas: out of scope. |
| +1 | The search field has focus the moment the popup opens: the user types at once. (Autofocus into a popup shown later can no-op silently — `.insights/feedback_nicegui_outbox_updatevalue_stomp.md`; a browser test asserts the focus.) |
| +2 | Word order does not matter: the query splits on whitespace and a node matches when **every** word occurs in its label, description or a search tag (each word may hit a different field). The New Node wizard gains it too. |
| +3 | (After live check 3.) A word matches only at the **start of a word** ("tick" no longer finds "sticks"), and results rank in four tiers: label starts with the query, every word in the label, in label or tags, some word only in the description; then by label. `search_tier` in `haywire/core/node/info.py` replaces `matches_query`; `NodeFactory.search_nodes` and the wizard (within its groups) order by it. |

## Out of scope: compatible nodes first

Ranking results by a port that fits the dragged wire needs each node class's ports without
building the node in the studio (a node declares its ports in `init()`, and some constructors
acquire hardware: `.insights/project_docs_gen_reentrancy.md`). Decided 2026-12-11 (R1 · D): the
port data comes from a per-library index written by `haywire docs`, which already builds every
node in a subprocess, linked with the library's examples, so nodes, ports and examples find each
other. That is its own feature issue, [#489](https://github.com/going-haywire/haywire/issues/489); learning ports from open graphs was rejected as a hack.
When it lands, the search ranks with the same compatibility rule `_try_auto_wire` uses, so the top
result is the node that actually wires.

## Changes

- `haywire/core/node/info.py`: `matches_query` splits on words (+2).
- haybale-graph-editor:
  - `SearchNodes` command; `GraphEditor._on_search_nodes` → canvas manager → sync request.
  - `surfaces/graph_context.py`: `NodeSearch` surface.
  - `panels/graph/menu/graph/context.py`: `CreateNodeMenuPanel` draws the tree only (as
    submenu rows); new `SearchNodesToolbarPanel` (icon); new `NodeSearchPanel` (field, results,
    keyboard navigation, focus).
  - `NodeMenuBuilder`: split search from tree (`show_search` stays for haybale-testing's copy).
  - `context_menu.py`: `on_node_search` intent on `IContextMenuProvider` and its re-declaration on
    `SessionContextMenuProvider` (the MRO trap in its docstring); `ContextMenuHandlers` routes
    the new canvas event; `open_node_search` verb for the toolbar icon.
- haywire-core UI: `canvas.vue` answers the sync request (pointer or centre, pending edge, pause);
  `event_definitions.py`: the request and answer events.
- Docs: graph-editor docs page for the menu and the shortcut; glossary only if a new term lands.

## Tests (coding standards §V)

- `matches_query`: word order, every word required, words across fields.
- Keymap: `Shift+A` binds `search_nodes` in the graph editor.
- Provider: `on_node_search` opens `NodeSearch` with the gesture state; picking a result calls
  `create_node_at_click` with the pending connection; the toolbar verb hands the gesture over.
- Context menu: no search field; the tree rows are there.
- Browser: `Shift+A` on the canvas opens the popup with the field focused; typing and Enter puts
  the node at the pointer; `Shift+A` during an edge drag wires the new node; Esc resumes the drag.

## Live check

In the worktree's studio (`python3 dev/scripts/studio.py start`): each browser case above by hand,
plus the toolbar icon, a text field focused elsewhere (`Shift+A` types an "A"), level mode below
EDIT (nothing opens). Table in the PR body.
