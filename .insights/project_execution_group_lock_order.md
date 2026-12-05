# Execution groups: lock order and the deferred restart

The design and the lock order: [ADR 0064](../docs/adr/0064-flows-that-share-a-node-share-a-runner.md)
(*Lock order*, D9 for the deferred stop and restart, D11 for the kill).

Traps the ADR does not carry:

- **A holder drops the validation lock before it waits.** `_validate_batch` checks "is this
  structural?" under the lock, drops it, holds the groups, then re-enters. Don't fold the
  hold inside the `with self._validation_lock:` block: a running frame may need that lock
  (a worker marking a node dirty takes it).
- **A mock graph hides the deferred restart.** `_on_entry_validation` schedules the restart
  with `graph._validation.call_soon(...)`. A test that drives it with a `MagicMock` graph
  must run `call_soon` inline (`side_effect = lambda fn: fn()`), or it sees no stop at all.
- **A kill must not block on a shared data node.** A group killed while another group is
  stuck inside a shared data node gives up on that node's `exec_lock`, in its frame
  (`_exclusive` returns when `exec_ctx.cancel` is set) and in `call_shutdown` (the node is
  skipped, stays retained and gets no `on_shutdown`). Symptom of getting it wrong: stopping
  abandons *both* groups instead of only the stuck one.
