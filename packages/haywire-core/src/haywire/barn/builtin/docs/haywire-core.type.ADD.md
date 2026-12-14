# Add

Grows a new port from whatever connects to it

A pin that grows a new port when something connects to it.

Connecting is the point: the node reads the connection and replaces the pin
with a real one, so `ADD` is a slot that has not been filled yet. It comes
in two forms, and the difference is what the new port's type will be.

Bare `ADD` is **undecided** — it takes the type from the other end:

```python
def init(self):
    self.add(ADD.as_inlet("in_0", on_connect="_resolve"))
```

An `INT` outlet connected to a bare `ADD` inlet gives an `INT` pin. Any
type connects, because there is nothing to convert to yet.

`ADD[T]` is **decided** — it stays `T` and lets the adapters convert:

```python
self.add(ADD[STRING].as_inlet("in_0", on_connect="_resolve"))
```

An `INT` outlet connected to an `ADD[STRING]` inlet gives a `STRING` pin
with a conversion on the edge. Only types that convert to `T` connect at
all: the edge fails to build, so the pin is never grown and nothing is
silently mistyped. The pin carries `T`'s colour with the `ADD` glyph, so it
shows what it accepts before the user drags.

Give the port an `on_connect` handler and rebuild it inside `rejig`:

```python
def _resolve(self, port, edge_wrapper):
    incoming = edge_wrapper._outlet_port.stored_type
    with self.rejig(include=[port.id]):
        self.add(incoming.as_inlet(port.id, on_connect="_resolve"))
```

The edge survives the swap and rebuilds against the new type on the next
validation pass. A handler that declines to retype leaves the pin as it is
and the edge passing values through untouched.

`ADD[T]` over a type that leaves its items unset, such as `ADD[ARRAY]`, is
decided in shape and open in its items: it takes any array, on whatever wire
the array's items travel, and a single value fails to build. Its wire key is
the wildcard, like bare `ADD`'s (see `is_open`).

Two bare `ADD` pins do not connect: neither end has a wire type for the edge to take.

A bare `ADD` accepts an edge of any wire type (data, control or callback), and
the edge carries the other end's, so a pin grown from it can be any of them.
A typed `ADD[T]` travels on `T`'s wire type.

Holds no value and renders no widget. Cannot be a config port — a config
never connects, so it could never resolve.

## Reference

- default: `{'value': None}`
- color: `#666666`
