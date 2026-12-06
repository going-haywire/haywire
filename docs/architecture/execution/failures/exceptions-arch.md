---
status: current
doc_template: system-reference
scope: What a run does when a node's worker raises — the report, the retry, the frame's failures list, and how far the run bails under the graph's on_exception_bail policy
see-also:
  - ../../../adr/0066-a-worker-exception-bails-by-run-policy.md
  - ../../errors/errors-arch.md
  - ../../graph/graph-arch.md
  - ../../../reference/glossary.md
---

# Worker exceptions — Architecture

When a node's worker raises, nothing after it may act on what it left behind: its outlets
still hold an earlier run's values. So the VM reports the exception, makes the node retry
at its next evaluation, and **bails**: it stops running the current branch, frame or run,
as the graph's run policy says. Once something has raised, the VM spends nothing on
efficiency; what matters is that the error is visible and the run reproducible
([ADR 0066](../../../adr/0066-a-worker-exception-bails-by-run-policy.md)).

## What happens

An exception raised while a node runs (resolving its dirty ports, `on_validate`, the
worker, or reading the worker's result) is caught by the VM, which:

1. **reports it**: it is logged, recorded in the [error ledger](../../errors/errors-arch.md)
   and shown on the node's card as its error badge;
2. **marks the node's data inlets dirty again**, so its next evaluation retries it with
   nothing edited, and a transient failure (an out-of-memory, a dropped camera frame)
   recovers on its own;
3. **lists it** in the frame's [`ExecutionContext.failures`](../../../reference/api/ExecutionContext.md#failures),
   with the node that raised it;
4. **bails**, as far as the policy says.

A data node that raises stops its control node's data flow: the control node does not
run. A control node that raises bails the same way.

## The bail policy

The graph's run policy `on_exception_bail`, saved with the haystack, says how far a run
gives up:

| Value | Effect |
| --- | --- |
| `branch` (default) | The current branch ends. Inside a loop, the loop goes on with its next iteration; otherwise the frame ends. |
| `frame` | The current frame ends. The next frame (a tick, a trigger) runs as usual. |
| `run` | The current frame ends and the graph's run stops. |

## Invariants

- The policy is read at each exception, so changing it applies to a running graph at once.
- `run` stops the graph from outside the runner thread, since stopping waits for the
  runners, and every session's haystack shows the run as stopped.
- The error badge shows while the node keeps failing: a worker error is cleared when the
  next frame of the flow that raised it starts, and set again if the node raises again. A
  stopped run keeps its errors on the cards; a new run clears them.
- The ledger keeps every occurrence, repeats merged with a count.
- A node that iterates (a loop over files) can compare the length of the frame's failures
  list before and after an iteration to see whether that iteration failed.
- The path without an exception pays one test per node; the benchmarks in
  `benchmarks/README.md` measure both paths.
