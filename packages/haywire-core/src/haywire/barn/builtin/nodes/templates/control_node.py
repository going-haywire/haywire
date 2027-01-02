"""The Control node template: the starting point for a node that runs when control reaches it."""

from __future__ import annotations

from haywire.api import EXEC, FLOAT, BaseNode, ExecutionContext, NodeType, NumberWidget, node


@node(
    label="Control Node",
    description="Runs when control reaches it, then passes control on.",
    menu="custom",
    node_type=NodeType.CONTROL,
    template=True,
)
class ControlNodeTemplate(BaseNode):
    """A control node: control in, control out, and one number through.

    Start here for a node that does something when the flow reaches it: send a
    message, start a device, change what the graph does next. To make it yours:

    - Declare your ports in `init()`. An `EXEC` inlet is where control arrives,
      an `EXEC` outlet where it leaves; data inlets and outlets sit beside them.
    - Act in `worker()`. Data inlets arrive as keyword arguments of the same
      name, and `self.out("<outlet id>", value)` sends a result. Return the id
      of the `EXEC` outlet control continues through; `None` continues through
      none of them.
    - Keep `node_type=NodeType.CONTROL`. A control node needs at least one
      `EXEC` inlet and at least one `EXEC` outlet. With several inlets,
      `context.control_pin` is the id of the one control came through.

    Two outlets make a branch:

    ```python
    def init(self):
        self.add(EXEC.as_inlet("execute", label="Execute"))
        self.add(FLOAT.as_inlet("x", label="X", widget=NumberWidget.config(), default=0.0))
        self.add(EXEC.as_outlet("positive", label="Positive"))
        self.add(EXEC.as_outlet("negative", label="Negative"))

    def worker(self, context, x: float = 0.0) -> str | None:
        return "positive" if x >= 0 else "negative"
    ```
    """

    def init(self):
        self.add(EXEC.as_inlet("execute", label="Execute"))
        self.add(FLOAT.as_inlet("x", label="X", widget=NumberWidget.config(), default=0.0))
        self.add(EXEC.as_outlet("exec", label="Then"))
        self.add(FLOAT.as_outlet("result", label="Result"))

    def worker(self, context: ExecutionContext, x: float = 0.0) -> str | None:
        self.out("result", x)
        return "exec"
