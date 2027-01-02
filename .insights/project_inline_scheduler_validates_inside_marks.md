# An inline scheduler validates inside the mark that asked for it

`SyncScheduler`, and `LoopScheduler` before the loop runs, call `_validate_batch` inside
`schedule()`. Every `mark_node_dirty`, `mark_edge_dirty` or `mark_graph_dirty` then runs a
whole batch on the spot, re-entrantly (the validation lock is an `RLock`), in the middle of
whatever code made the mark. The studio's debounced `LoopScheduler` runs the same batch
later, once that code has returned. Tests, headless scripts (the example re-save recipe)
and a macro's interior use the inline schedulers, so code that is safe in the studio can
misbehave only there, or only in the studio.

## The trap

A batch spreads a node's reason to its edges and links them, and a link runs the ports'
`on_connect`, which may retype or grow ports. Run inside code that is still shaping the
node, it reshapes ports that code has not finished.

The case that bit: a rebuild (Restore, Dismiss, Reset, undo, hot reload) builds a node that
is already registered, so each `add()` in its `init()` marks it structurally dirty. Inline,
the batch linked the node's edges into its half-declared slots; `on_connect` resolved and
grew them before `init()` returned, and `_snapshot_declaration` took the linked shape as
what the class declares. The save wrote it into the file's `declarations` table, and every
later load reset the node again (#795). `NodeWrapper.build` therefore holds the node's own
structural marks until the build is done (`_building`, `_marked_while_building`).

## What to do

- Code that marks a graph dirty and then reads the state it is still building: assume the
  batch has already run, under an inline scheduler.
- A behaviour seen only in a test or a headless script, never in the studio (or the reverse):
  compare the two schedulers first. Rerunning a headless repro with
  `ThreadingTimerScheduler` and `force_validation()` shows the studio's order.
