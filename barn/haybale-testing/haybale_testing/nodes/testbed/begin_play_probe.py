from __future__ import annotations

from haywire.api import EXEC, FLOAT, BaseNode, ExecutionContext, NodeType, SystemEvent, SystemEventType, node


# --8<-- [start:begin_play_probe_node]
@node(
    label="Begin Play Probe",
    description="Test version of BeginPlay — triggered once when execution starts",
    menu="testing/events",
    search_tags=["test", "start", "init", "begin", "event"],
    node_type=NodeType.EVENT,
)
class BeginPlayProbeNode(BaseNode):
    """Test-only event node triggered when execution starts."""

    def init(self):
        self.add(EXEC.as_outlet("exec", label="Execute"))
        self.add(FLOAT.as_outlet("timestamp", label="Start Time"))

    def post_init(self):
        self.event_subscription = SystemEvent(SystemEventType.BEGIN_PLAY)

    def worker(self, context: ExecutionContext) -> str | None:
        import time

        self.out("timestamp", time.time())
        return "exec"


# --8<-- [end:begin_play_probe_node]
