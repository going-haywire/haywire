# Data Node

Computes a value from its inputs each time the graph runs.

A data node: one number in, one number out.

Start here for a node that turns inputs into outputs. To make it yours:

- Declare your ports in `init()`. Each `self.add(...)` adds one inlet or
  outlet; the id you give it (`"x"`, `"result"`) is how the worker names it.
- Compute in `worker()`. Every inlet arrives as a keyword argument of the
  same name. Send each result with `self.out("<outlet id>", value)`.
- Keep `node_type=NodeType.DATA` for a node that only computes. A data node
  needs at least one data outlet.

```python
def worker(self, context, x: float = 0.0) -> None:
    self.out("result", x * 2)
```

## Inlets

- **X** · `FLOAT` — The number to compute from

## Outlets

- **Result** · `FLOAT` — The value computed from X

## Reference

- Ports: `x` (`haywire-core:type:FLOAT`), `result` (`haywire-core:type:FLOAT`)
