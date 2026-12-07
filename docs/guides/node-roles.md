---
status: current
doc_template: guide
scope: Read when choosing a node's role — one worked example each of CONTROL (dispatch by control pin), DATA (pure compute), EVENT (with its matching emitter) and LOOPBACK (round-trip with break)
see-also:
  - ../components/nodes/node-canon.md
  - ./ports.md
  - ../architecture/execution/callbacks/callbacks-arch.md
  - ../reference/glossary.md
---

# Node roles — worked examples

A node declares its role with `node_type=` on [`@node`](../reference/api/node.md), and the
role decides how the graph runs it. Each role asks for certain ports, checked when the
graph is validated: [`NodeType`](../reference/api/NodeType.md). The rest of authoring a
node (lifecycle, worker, ports, reconfiguring) is in the
[node canon](../components/nodes/node-canon.md); this page shows only what is distinctive
about each role.

## CONTROL — follows control flow

A control node has at least one [`EXEC`](../reference/api/types.md#exec) inlet and one
outlet. Its worker returns the id of the outlet control continues from
([`BaseNode.worker`](../reference/api/BaseNode.md#worker)). With several control inlets,
[`ExecutionContext.control_pin`](../reference/api/ExecutionContext.md#control_pin) says
which one fired (the [loop](#loopback-round-trip-with-break) below dispatches on it).

Source: `barn/haybale-testing/haybale_testing/nodes/testbed/callback_emit_probe.py`

```python
--8<-- "barn/haybale-testing/haybale_testing/nodes/testbed/callback_emit_probe.py:callback_emit_probe_node"
```

from: `CallbackEmitProbeNode` — registry_key: `haybale-testing:node:CallbackEmitProbeNode`

One control inlet, `execute`, and one outlet, `exec`, which the worker returns. On the way
it emits callbacks to the listeners its pooled inlet collects
([ports](./ports.md#a-pooled-inlet-in-the-worker)).

## DATA — pure compute

A data node has no control pins. It runs when a downstream node needs one of its outputs
and a port of it changed; its worker writes with `self.out()` and returns `None`.

Source: `barn/haybale-testing/haybale_testing/nodes/testbed/add_float_probe.py`

```python
--8<-- "barn/haybale-testing/haybale_testing/nodes/testbed/add_float_probe.py:add_float_probe_node"
```

from: `AddFloatProbeNode` — registry_key: `haybale-testing:node:AddFloatProbeNode`

## EVENT — the entry point of a flow

An event node has no inlet with a pin. It starts a control flow when its event fires:
the event is [`BaseNode.event_subscription`](../reference/api/BaseNode.md#event_subscription),
set in [`BaseNode.post_init`](../reference/api/BaseNode.md#post_init).

### A system event

Source: `barn/haybale-testing/haybale_testing/nodes/testbed/begin_play_probe.py`

```python
--8<-- "barn/haybale-testing/haybale_testing/nodes/testbed/begin_play_probe.py:begin_play_probe_node"
```

from: `BeginPlayProbeNode` — registry_key: `haybale-testing:node:BeginPlayProbeNode`

It subscribes to [`SystemEvent`](../reference/api/SystemEvent.md)
([`SystemEventType.BEGIN_PLAY`](../reference/api/SystemEventType.md)), so it runs once when
execution starts, and returns `"exec"` to start its flow.

### A callback and its emitter

A [`CallbackEvent`](../reference/api/CallbackEvent.md) subscription lets one flow start
another by name. A listener needs an emitter, so the two come as a pair.

**Listener.** Source: `barn/haybale-example/haybale_example/nodes/emits/callback_event.py`

```python
--8<-- "barn/haybale-example/haybale_example/nodes/emits/callback_event.py:callback_event_node"
```

from: `CallbackEventNode` — registry_key: `haybale-example:node:CallbackEventNode`

The example subscribes through a private method of its delivery bag, until [#424](https://github.com/going-haywire/haywire/issues/424) is fixed;
copy its shape, not that call.

**Emitter.** Source: `barn/haybale-example/haybale_example/nodes/emits/callback_emit.py`

```python
--8<-- "barn/haybale-example/haybale_example/nodes/emits/callback_emit.py:callback_emit_node"
```

from: `CallbackEmitNode` — registry_key: `haybale-example:node:CallbackEmitNode`

What the pair shows:

- **The wire is a callback pin.** The listener offers its name on a
  [`CALLBACK`](../reference/api/types.md#callback) outlet, which fans out, so one listener
  serves any number of emitters; the emitter collects every listener linked to its pooled
  inlet ([ports](./ports.md)).
- **One emit, many listeners.**
  [`ExecutionContext.emit_callback`](../reference/api/ExecutionContext.md#emit_callback)
  takes one name or several; naming every listener in one emit lets the listeners set to
  *Pooled* share it.
- **Delivery is a setting.** The listener's [`DeliverySettings`](../reference/api/DeliverySettings.md)
  bag ([`bag`](../reference/api/bag.md)) gives it *Every* or *Pooled*, passed into its
  subscription and re-read when the setting changes
  ([callbacks](../architecture/execution/callbacks/callbacks-arch.md#delivery-every-or-pooled)).
- **The payload arrives with the trigger:**
  [`ExecutionContext.trigger`](../reference/api/ExecutionContext.md#trigger).
- **A changed subscription rebuilds the flows.** After replacing its subscription, the
  listener calls
  [`NodeWrapper.request_graph_reassembly`](../reference/api/NodeWrapper.md#request_graph_reassembly).

How callbacks are dispatched: [callbacks](../architecture/execution/callbacks/callbacks-arch.md).

## LOOPBACK — round-trip with break

A loopback node fires an outlet, control runs through the nodes downstream, and returns
to the node, which runs its worker again. The loop body is the outlet declared with
`needs_loopback=True` ([`DataPort.needs_loopback`](../reference/api/DataPort.md#needs_loopback));
another outlet is the exit.

Source: `barn/haybale-core/haybale_core/nodes/for_loop.py`

```python
--8<-- "barn/haybale-core/haybale_core/nodes/for_loop.py:for_loop_node"
```

from: `ForLoopNode` — registry_key: `haybale-core:node:ForLoopNode`

The worker tells three entries apart by
[`ExecutionContext.control_pin`](../reference/api/ExecutionContext.md#control_pin): `execute`
starts the loop, `break_loop` ends it early through `stopped`, and a return from the body
steps it, through `loop_body` again or out through `completed`. The loop's state lives on
the node, set up in [`BaseNode.post_init`](../reference/api/BaseNode.md#post_init), since it
spans many worker calls.
