from __future__ import annotations

from haywire.api import EXEC, STRING, BaseNode, NodeType, node


@node(
    label="Print",
    description="Print to the haywire UI console",
    menu="core/utils",
    node_type=NodeType.CONTROL,
)
class PrintNode(BaseNode):
    """Prints a message to the haywire ui console."""

    def init(self):
        # Control flow
        self.add(EXEC.as_inlet("exec", label="Run", description="Prints Message to the studio console"))
        self.add(EXEC.as_outlet("done", label="Done", description="Fires once the message is printed"))

        # Data input
        self.add(STRING.as_inlet("message", description="The text to print", default="Hello, World!"))

    def worker(self, context):
        message = self.value("message")
        print(message)  # noqa: T201 (the node's purpose: the studio log shows stdout)
        return "done"
