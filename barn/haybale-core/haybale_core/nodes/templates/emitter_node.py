"""The Emitter node template: the starting point for a node that triggers other flows with callbacks."""

from __future__ import annotations

from haywire.api import (
    CALLBACK,
    EXEC,
    FLOAT,
    BacklogSettings,
    BaseNode,
    ExecutionContext,
    NodeType,
    NumberWidget,
    bag,
    node,
)


@node(
    label="Emitter Node",
    description="Runs when control reaches it and triggers the flows of the listeners linked to it.",
    menu="custom",
    node_type=NodeType.CONTROL,
    template=True,
)
class EmitterNodeTemplate(BaseNode):
    """An emitter: control in and out, and a callback to every linked listener.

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
    """

    backlog = bag(BacklogSettings)

    def init(self):
        # Optional dependency for a copy in another library: its module imports without haybale-core.
        from haybale_core.types import POOLED

        self.add(EXEC.as_inlet("execute", label="Execute"))
        self.add(FLOAT.as_inlet("x", label="X", widget=NumberWidget.config(), default=0.0))
        self.add(POOLED[CALLBACK].as_inlet("listeners", label="Trigger"))
        self.add(EXEC.as_outlet("exec", label="Then"))

    def worker(self, context: ExecutionContext, x: float, listeners: dict) -> str | None:
        context.emit_callback(
            event_name=list(listeners.values()), payload={"value": x}, backlog=self.backlog
        )
        return "exec"
