"""Control nodes of each shape the structural validator tells apart."""

from __future__ import annotations

from haywire.api import CALLBACK, EXEC, BaseNode, ExecutionContext, NodeType, node


@node(label="Passing", node_type=NodeType.CONTROL)
class PassingNode(BaseNode):
    """An EXEC inlet and an EXEC outlet."""

    def init(self):
        self.add(EXEC.as_inlet("exec_in"))
        self.add(EXEC.as_outlet("exec_out"))

    def worker(self, context: ExecutionContext) -> str | None:
        return "exec_out"


@node(label="No Inlet", node_type=NodeType.CONTROL)
class NoInletNode(BaseNode):
    """An EXEC outlet alone."""

    def init(self):
        self.add(EXEC.as_outlet("exec_out"))

    def worker(self, context: ExecutionContext) -> str | None:
        return "exec_out"


@node(label="No Outlet", node_type=NodeType.CONTROL)
class NoOutletNode(BaseNode):
    """An EXEC inlet alone."""

    def init(self):
        self.add(EXEC.as_inlet("exec_in"))

    def worker(self, context: ExecutionContext) -> str | None:
        return None


@node(label="Callback Relay", node_type=NodeType.CONTROL)
class CallbackRelayNode(BaseNode):
    """A CALLBACK inlet and a CALLBACK outlet, and no EXEC port."""

    def init(self):
        self.add(CALLBACK.as_inlet("in"))
        self.add(CALLBACK.as_outlet("out"))

    def worker(self, context: ExecutionContext) -> str | None:
        return None
