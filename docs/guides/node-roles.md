---
status: draft
doc_template: guide
scope: Worked examples of each node role — CONTROL (multi-pin dispatch), DATA (pure compute), EVENT (with matching emitter), LOOPBACK (round-trip with break)
see-also:
  - ../components/nodes/node-canon.md
  - ./ports.md
  - ../architecture/execution/callbacks/callbacks-arch.md
  - ../reference/glossary.md
---

# Node roles — worked examples

The node authoring API — the [`@node`](../reference/api/node.md) decorator, lifecycle hooks, the worker contract, port access, `rejig()`, groups — is documented in [components/nodes/node-canon](../components/nodes/node-canon.md). This guide shows what's distinctive about each **role**: CONTROL, DATA, EVENT, and LOOPBACK. Each example is minimal — only the role-specific bits are explained inline; everything else is in the canon.

## CONTROL — multi-pin dispatch

A CONTROL node has at least one EXEC inlet *and* outlet. When it has **multiple** EXEC inlets, the worker uses `context.control_pin` to discover which one fired and dispatch accordingly.

Source: `barn/haybale-testing/haybale_testing/nodes/testbed/callback_emit_probe.py`

`CallbackEmitProbeNode` is a CONTROL node with one EXEC inlet (`execute`) and one EXEC outlet (`exec`). It also demonstrates `POOLED[CALLBACK]` as an inlet, `post_init()` for non-serializable state, and dispatching via `context.emit_callback`:

```python
--8<-- "barn/haybale-testing/haybale_testing/nodes/testbed/callback_emit_probe.py:callback_emit_probe_node"
```

from: `CallbackEmitProbeNode` — registry_key: `haybale-testing:node:CallbackEmitProbeNode`

**Role-specific:** EXEC inlet (`execute`) + EXEC outlet (`exec`) makes this CONTROL. The worker returns the outlet ID `"exec"` to continue control flow. `context.emit_callback(event_name=..., payload=...)` dispatches to listener nodes by name. `POOLED[CALLBACK].as_inlet(...)` collects all connected listener IDs into a dict.

## DATA — pure compute

A DATA node has **no EXEC ports**. It runs only when a downstream CONTROL node demands one of its outputs. Its worker returns `None` and writes results via `self.out(...)`.

Source: `barn/haybale-testing/haybale_testing/nodes/testbed/add_float_probe.py`

`AddFloatProbeNode` is the minimal DATA node: two FLOAT inlets, one FLOAT outlet, worker adds them and returns `None`:

```python
--8<-- "barn/haybale-testing/haybale_testing/nodes/testbed/add_float_probe.py:add_float_probe_node"
```

from: `AddFloatProbeNode` — registry_key: `haybale-testing:node:AddFloatProbeNode`

**Role-specific:** no EXEC ports, returns `None`, runs lazily on demand from downstream.

## EVENT — `event_subscription`

An EVENT node has no EXEC inlet either, but unlike DATA it is an **entry point** of a control flow: it runs when an event source fires. The role-defining hook is `self.event_subscription`, set in `post_init()`.

### System event

Source: `barn/haybale-testing/haybale_testing/nodes/testbed/begin_play_probe.py`

`BeginPlayProbeNode` fires once when execution starts, emitting the current timestamp:

```python
--8<-- "barn/haybale-testing/haybale_testing/nodes/testbed/begin_play_probe.py:begin_play_probe_node"
```

from: `BeginPlayProbeNode` — registry_key: `haybale-testing:node:BeginPlayProbeNode`

**Role-specific:** `event_subscription = SystemEvent(SystemEventType.BEGIN_PLAY)` in `post_init()`. No EXEC inlet — the framework dispatches the event source instead. Worker returns the outlet ID `"exec"` to trigger control flow.

### Callback event pair (listener + emitter)

`event_subscription` also accepts [`CallbackEvent(event_name=...)`](../reference/api/CallbackEvent.md), which lets one node trigger another by name. A callback listener needs a matching emitter, so we show the pair together.

**Listener** — source: `barn/haybale-example/haybale_example/nodes/emits/callback_event.py`

`CallbackEventNode` listens for named callbacks from other flows. It broadcasts its own ID via a [`CALLBACK`](../reference/api/types.md#callback) outlet so emitters can wire to it, and updates its `event_subscription` dynamically when the config changes:

```python
--8<-- "barn/haybale-example/haybale_example/nodes/emits/callback_event.py:callback_event_node"
```

from: `CallbackEventNode` — registry_key: `haybale-example:node:CallbackEventNode`

**Emitter** — source: `barn/haybale-example/haybale_example/nodes/emits/callback_emit.py`

`CallbackEmitNode` is the CONTROL counterpart: it has an EXEC inlet, reads connected listener IDs via `POOLED[CALLBACK]`, and emits to them via `context.emit_callback`:

```python
--8<-- "barn/haybale-example/haybale_example/nodes/emits/callback_emit.py:callback_emit_node"
```

from: `CallbackEmitNode` — registry_key: `haybale-example:node:CallbackEmitNode`

**What the pair shows:**

- **One listener, many emitters:** a [`CALLBACK`](../reference/api/types.md#callback) outlet fans out by its link ceiling, so a listener needs no flag to target several emitters (port detail in [guides/ports](./ports.md)).
- **`POOLED[CALLBACK].as_inlet(...)`** on the emitter collects all connected listener IDs into a dict (port detail in [guides/ports](./ports.md)).
- **`context.emit_callback(event_name=..., payload=...)`** dispatches to subscribers. Passing every subscriber name in one emit lets listeners set to *Pooled* share the callback.
- **`delivery = bag(DeliverySettings)`** on the listener gives it the *Delivery* setting (Every / Pooled), passed into [`CallbackEvent(delivery=...)`](../reference/api/CallbackEvent.md) and re-read when the setting changes. See [callbacks §2.5](../architecture/execution/callbacks/callbacks-arch.md#25-delivery-every-or-pooled).
- **`context.trigger.payload`** delivers the emitter's payload to the listener's worker.
- **`wrapper.request_graph_reassembly()`** is called when the subscription changes so the flow graph is rebuilt with the new wiring.

For the framework's dispatch model — listener registration by the Interpreter, the callback wire type, CallbackManager — see [architecture/execution/callbacks](../architecture/execution/callbacks/callbacks-arch.md).

## LOOPBACK — round-trip with break

A LOOPBACK node fires an EXEC outlet, control flows through downstream nodes, and **returns to the same node** to run its worker again. The role-defining marker is `needs_loopback=True` on the body outlet.

Source: `barn/haybale-core/haybale_core/nodes/for_loop.py`

`ForLoopNode` iterates from `start` to `end` with a configurable `step`. A second EXEC inlet (`break_loop`) provides early exit:

```python
--8<-- "barn/haybale-core/haybale_core/nodes/for_loop.py:for_loop_node"
```

from: `ForLoopNode` — registry_key: `haybale-core:node:ForLoopNode`

**Role-specific:**

- **`needs_loopback=True`** on `loop_body` declares the round-trip: the VM remembers this node and returns control to it after the body completes.
- **`context.control_pin` dispatch** distinguishes three cases: `'execute'` (first entry), `'break_loop'` (early exit), and anything else (re-entry from the body). This is the same `control_pin` mechanism shown in the CONTROL example, used here for iteration state.
- **`post_init()`** initialises instance variables for loop state (index, end, step) — these survive across the multiple worker calls that make up one loop run.
