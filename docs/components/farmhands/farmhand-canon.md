---
serve: product
status: current
doc_template: canonical-example
scope: Read when adding Farmhand tools for agents to a library — @farmhand, the Farmhand base class, FarmhandContext, FarmhandError, input schemas, resources vs tools, agent-facing output
see-also:
  - ../../architecture/studio/studio-arch.md
  - ../../reference/glossary.md
---

# Farmhand — Canonical Example

A **Farmhand tool** is one MCP tool that a running studio offers the agent attached to it
(Claude Code, Claude Desktop, any MCP client): list what is installed, inspect a node,
change a graph, read the error ledger. A node runs in a graph and a panel draws in the
studio; a tool runs for an agent that drives the studio. You write one when your library
can do something an agent should be able to ask for. Text an agent should only read,
docs or a library's overview, is a resource (`farmhand://docs/…`, `farmhand://library/…`),
not a tool ([studio](../../architecture/studio/studio-arch.md)).

## The contract

| You write | What it is | Contract |
|---|---|---|
| the decorator | the tool's id, what the agent reads, consent hints, who may call it | [`@farmhand`](../../reference/api/farmhand-function.md), [`ToolAnnotations`](../../reference/api/ToolAnnotations.md) |
| the class | one tool | [`Farmhand`](../../reference/api/Farmhand.md) |
| `run()` | `async`; its parameters are the tool's arguments | [`Farmhand.run`](../../reference/api/Farmhand.md#run), [`Farmhand.input_schema`](../../reference/api/Farmhand.md#input_schema) |
| the facade | state, registries, broadcasts, blocking work, progress, one undo step | [`FarmhandContext`](../../reference/api/FarmhandContext.md) |
| an expected failure | a stable code, the ids involved, the next step | [`FarmhandError`](../../reference/api/FarmhandError.md) |
| a list | one page, and a note when it is not all | [`truncation_note`](../../reference/api/truncation_note.md) |

A library registers its `farmhands/` folder with
[`FarmhandRegistry`](../../reference/api/FarmhandRegistry.md); a tool's MCP name is
`<library>_<registry id>` ([`Farmhand.mcp_name`](../../reference/api/Farmhand.md#mcp_name)).

## Examples

### A minimal tool

```python
--8<-- "barn/haybale-testing/haybale_testing/farmhands/echo_tool.py:echo_tool"
```

from: `EchoTool` — registry_key: `haybale-testing:farmhand:echo`

`instructions=` is all an agent reads before it calls; the input schema comes from
`run()`'s signature, here one required string. `tests/farmhand/test_tool_examples.py`
checks the MCP name, the schema and the result, and for its failing twin `FailTool` the
error's code and ids.

### A list an agent can act on

```python
--8<-- "barn/haybale-studio/haybale_studio/farmhands/catalog.py:list_libraries_tool"
```

from: `StudioListLibrariesTool` — registry_key: `haybale-studio:farmhand:list_libraries`

Four fields a row, the rest behind `detail=true`; one page by `limit` and `offset`, with
the note in `summary`; a `help` naming the calls that come next.
`tests/farmhand/test_baseline_tools.py` checks the paging and that synthetic libraries
stay out by default.

## Rules

What makes a tool work:

- **Write `instructions=` for an agent:** what the tool does, when to call it and when
  not, what each argument takes. Omitting it raises `TypeError`; a restated label leaves
  the agent guessing.
- **`run()` is `async`, and blocking work goes through
  [`await ctx.offload(...)`](../../reference/api/FarmhandContext.md#offload).** The
  tool runs on the studio's own event loop.
- **Raise `FarmhandError` for every expected failure,** with a stable code an agent can
  branch on, and `help=` naming the call that fixes it whenever that is known where you
  raise. A bare `ValueError` reaches the agent as an unstructured failure.
- **Reach the studio through `ctx`.** After a change an open editor should show, call
  [`ctx.broadcast(signal)`](../../reference/api/FarmhandContext.md#broadcast); a tool that changes a graph
  through an editor calls [`ctx.fence(editor)`](../../reference/api/FarmhandContext.md#fence) first, so the
  whole call is one undo step.
- **Declare `requires=`.** The default is `edit`. A tool that only reads declares `view`
  and sets `read_only_hint=True`; the hint informs the client's consent prompt and never
  sets the tier ([ADR 0027](../../adr/0027-studio-authentication.md)).
- **Use [`input_schema_override`](../../reference/api/Farmhand.md#input_schema_override) for what a type
  hint cannot say:** an `enum`, bounds,
  descriptions. It replaces the derived schema.

What makes it usable by an agent. A tool passes its tests without any of these; they come
from [AXI](https://axi.md), adapted to MCP:

- **Return the least that lets the agent act.** Three or four fields a row (an id, a
  label, a status), the rest behind `detail=true`; never `asdict()` a dataclass into a
  row. Where the whole answer is large, let the caller choose on each axis (which
  sections, how deep, which rows), cheapest by default.
- **Never hide that something was withheld.** A list takes `limit` and `offset` and
  appends `truncation_note()` to its `summary`. One large value, a source file or a
  document, is capped by default, reports its total size and takes `full=true`.
- **Write a `summary`, and say what to do next.** Every result carries a `summary` worth
  reading. A list or a change carries a `help` naming the next call, filled in with the
  ids you hold; a detail view needs none.
- **Report only what the framework records.** Infer no causes, and report a filter's miss
  only when it is real. Show the agent what the user sees: a field hidden from the user
  is listed collapsed, neither omitted nor in full.
- **Check that a value serializes.** The host serializes a result with `default=str`
  ([`Farmhand.run`](../../reference/api/Farmhand.md#run)), so a mesh or a frame arrives as its `repr`. Send a marker instead
  (`value_omitted: "<type>"`), and resolve a callable `options` in a `widget_config`
  before you send it.
- **Read a write back.** A setting drops a value its validator refuses without raising,
  so a tool that writes one reads it back and reports a refusal.
