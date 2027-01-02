from __future__ import annotations

import logging

from haywire.api import EXEC, STRING, BaseNode, ExecutionContext, MenuWidget, NodeType, TextWidget, node

# Lives under the `haywire` namespace
logger = logging.getLogger("haywire.nodes.logger")

_SEVERITIES = ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]


@node(
    label="Logger",
    description="Log a message to the Python logging system at a configurable severity",
    menu="core/utils",
    node_type=NodeType.CONTROL,
)
class LoggerNode(BaseNode):
    """Logs a message through Python's logging system at a configurable severity.

    can be configured to log at DEBUG, INFO, WARNING, ERROR, or CRITICAL levels
    by setting the `severity` config property. The message is prepended with a user-defined string.
    """

    def init(self):
        # Control flow
        self.add(
            EXEC.as_inlet(
                "exec", label="Run", description="Logs Prepend followed by Message at the chosen severity"
            )
        )
        self.add(EXEC.as_outlet("done", label="Done", description="Fires once the message is logged"))

        self.add(
            STRING.as_config(
                "severity",
                label="Severity",
                description="Log level the message is logged at",
                widget=MenuWidget.config(properties={"options": _SEVERITIES}),
                default="INFO",
            )
        )

        # Data input
        self.add(
            STRING.as_inlet(
                "prepend",
                label="Prepend",
                description="Text put before Message, with no space between",
                default="My Message to you:",
                widget=TextWidget.config(),
            )
        )

        # Data input
        self.add(STRING.as_inlet("message", description="The text to log", default="Hello, World!"))

    def worker(self, context: ExecutionContext, prepend: str) -> str | None:
        message = self.value("message")
        level = getattr(logging, self.value("severity"), logging.INFO)
        logger.log(level, prepend + message)
        return "done"
