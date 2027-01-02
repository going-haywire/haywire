# Emitter Node

Runs when control reaches it and triggers the flows of the listeners linked to it.

An emitter: control in and out, and a callback to every linked listener.

Start here for a node that starts other flows: a timer, a device that
reports events, a button. A listener, such as a Tick Event, links its
`Listen` outlet to this node's `Trigger` inlet; each time this node emits,
every linked listener runs its flow with the payload. To make it yours:

- Keep the `Trigger` inlet. It is pooled: one entry per linked listener,
  keyed by edge, each the name that listener subscribes under.
- Emit in `worker()`, or from a thread of your own for a node that emits
  on its own time. Pass every listener's name in one
  `context.emit_callback(...)`: listeners set to Pooled then share the
  callbacks, and the node's Backlog settings hold the ones waiting.
- Put what the listeners need in the payload, a dict of plain values.
- Keep `node_type=NodeType.CONTROL` and the `EXEC` inlet and outlet, and
  return the id of the `EXEC` outlet control continues through.

A payload of two values:

```python
def worker(self, context, x: float, listeners: dict) -> str | None:
    context.emit_callback(
        event_name=list(listeners.values()),
        payload={"value": x, "double": x * 2},
        backlog=self.backlog,
    )
    return "exec"
```

## Inlets

- **Execute** · `EXEC` — Signal for controlling execution flow between nodes
- **X** · `FLOAT` — Decimal number
- **Trigger** · `POOLED` — Multi-source aggregation

## Outlets

- **Then** · `EXEC` — Signal for controlling execution flow between nodes

## Settings

- **Backlog Size** (backlog) · default `16` — How many events wait while every pooled listener is busy.
- **When Full** (backlog) · default `'Drop oldest'` — Drop oldest makes room by losing the oldest waiting event. Wait holds the emitter up to 5 s for room, then loses the new event.

## Reference

- Ports: `execute` (`haywire-core:type:EXEC`), `x` (`haywire-core:type:FLOAT`), `listeners` (`haybale-core:type:POOLED`), `exec` (`haywire-core:type:EXEC`)
- Settings: `backlog.size`, `backlog.full`
