"""Test-only node whose ports record what their ``on_change`` handler receives."""

from __future__ import annotations

from typing import Any

from haywire.api import FILE_PATH, BaseNode, ExecutionContext, NodeType, node


@node(
    label="On Change Probe",
    description="Test-only: a file path inlet and config that record what their change handler receives.",
    menu="testing/testbed",
    search_tags=["test", "on_change", "path"],
    node_type=NodeType.DATA,
)
class OnChangeProbeNode(BaseNode):
    """Data node with a `File Path` inlet `path_in`, config `path_config` and outlet `path_out`.

    Each change to either port appends the port's id and the value its handler
    received to `heard`.
    """

    def init(self) -> None:
        self.add(FILE_PATH.as_inlet("path_in", on_change="_record"))
        self.add(FILE_PATH.as_config("path_config", on_change="_record"))
        self.add(FILE_PATH.as_outlet("path_out"))

    def post_init(self) -> None:
        self.heard: list[tuple[str, Any]] = []

    def _record(self, port: Any, value: Any) -> None:
        self.heard.append((port.id, value))

    def worker(self, context: ExecutionContext) -> str | None:
        return None
