---
status: current
doc_template: system-reference
scope: How failures on the studio's main pathways reach the error ledger — Refusal versus failure, the reporting helpers, the named error boundaries, the ledger's dedup, and the studio's safety net
see-also:
  - ../../adr/0061-errors-reach-the-ledger-at-named-boundaries.md
  - ../execution/failures/exceptions-arch.md
  - ../../reference/coding-standards.md
  - ../../components/farmhands/farmhand-canon.md
---

# Errors — Architecture

Every failure on the studio's editing, running, load and save, hot-reload and Farmhand
pathways, and every detected loss of a user's work, lands in the **error ledger** with the
context to act on it: the Errors editor shows it with its unseen badge, and agents read it
through Farmhand. Expected rejections do not. Inner code raises plain Python exceptions; a
short, named list of **error boundaries** records them
([ADR 0061](../../adr/0061-errors-reach-the-ledger-at-named-boundaries.md)).

## Three outcomes

| Outcome | What it is | Where it goes |
|---|---|---|
| **Refusal** | An expected rejection that correct code can reach: bad input, a stale id after another session's edit, a name collision. Raised as [`Refusal`](../../reference/api/Refusal.md); [`FarmhandError`](../../reference/api/FarmhandError.md) is one. | Back to the caller: a `False`, a toast with its own message, `[refused] …` for an agent. Never the ledger. |
| **Failure** | Any other exception, `ValueError` included: only a bug or a broken environment reaches it. | The ledger as an error, then the boundary's own fallback. |
| **Detected loss** | Something of the user's silently dropped, found by a check rather than raised. | The ledger as a warning. |

**Sorting a raise:** if correct code can reach it, raise `Refusal`; if only a bug can, raise
anything else.

## Parts

| Part | Responsibility |
|---|---|
| [`report_failure`](../../reference/api/report_failure.md) | Records a caught exception with the boundary's context, lets a refusal through, never raises. Its loss counterpart records a warning. |
| Error boundary | A catch on a main pathway that reports what the code below it raised, then keeps its fallback: return `False`, go on with the next item, or toast. |
| Error ledger | The bounded, in-memory list of recorded failures, with seen and unseen entries, that the Errors editor and Farmhand read. [`ErrorLogged`](../../reference/api/ErrorLogged.md) and [`ErrorLedgerChanged`](../../reference/api/ErrorLedgerChanged.md) announce changes. |
| Studio safety net | Records what escapes a UI handler, a thread or the event loop. |

## The boundaries

| Pathway | `operation` | A `Refusal` there |
|---|---|---|
| A UI handler or timer | `UI handler` | toasted with its own message, not recorded |
| A thread, an uncaught exception, the asyncio loop | `Thread`, `Uncaught`, `Asyncio` | not recorded; the replaced hook still runs |
| An edit through the edit route | `Apply edit`, `Reset nodes` | `False`, not recorded |
| Undo and redo | `Undo`, `Redo` | recorded |
| A validation pass, per node and per edge | `Validate node`, `Validate edge` | not recorded |
| A signal subscriber, a cross-session broadcast | `Signal handler`, `Signal broadcast` | recorded |
| A Farmhand tool call | `Farmhand tool` | rendered `[refused] …` or `[code] …`, not recorded |
| Loading and saving a graph | `Load graph`, `Save graph` | recorded |
| Hot reload | `Hot reload` | recorded |
| Updating a macro from its placement | `Update Macro` | not recorded |

A worker's exception is not a boundary's: the VM records it and bails by the graph's run
policy ([worker exceptions](../execution/failures/exceptions-arch.md)). Node builds, edges,
assembly, library scans, widget and editor construction, and an editor's draw, focus, blur
and close request record their own failures with richer context, a `Refusal` included; a
boundary that catches one of those adds nothing twice. An editor's `@redraw_on` and
`@react_on` handlers are signal subscribers; the graph canvas's events are UI handlers.

## Invariants

- A refusal never reaches the ledger unless a boundary decides it is a failure there
  (undo and redo, load and save, hot reload, signals). An undoable action passes a refusal
  through unchanged, so it reaches the boundary as a refusal.
- Context set closer to the failure wins: a boundary only fills what an exception does not
  already name. `graph_id` is always the runtime graph's id.
- One raised exception is one entry, however many boundaries report it.
- A repeat of a failure whose entry is still unseen merges into it with a count, adds no
  entry and notifies no one, so a failure raised every frame prints once until it is seen.
  A repeat of a seen or deleted entry is a new entry.
- A Farmhand error line names its entry, so an agent can point the user at it.
- Only the studio installs the safety net. Core, the CLI and tests reach the ledger only
  through the boundaries.

**Adding a boundary.** Pick a catch on a pathway in scope whose fallback swallows a real
failure, keep the fallback, report with an `operation` a user would recognise and the
context you hold, and decide whether a refusal there is the user's (the default) or a
failure. The rules for raising and catching are [CS-E1 to CS-E3](../../reference/coding-standards.md#e-errors).
