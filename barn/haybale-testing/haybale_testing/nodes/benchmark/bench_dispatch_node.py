"""FROZEN benchmark node — DO NOT EDIT.

Used by the ``node_execute_bare`` micro-benchmark (see ``benchmarks/cases.py``).
It measures the per-node dispatch cost of ``BaseNode._execute`` with no data ports
and no edges, so the number reflects framework overhead only. Its one EXEC inlet and
outlet make it a valid control node. Editing it shifts the baseline; add a new frozen
node instead.
"""

from __future__ import annotations

from haywire.api import EXEC, BaseNode, ExecutionContext, NodeType, node


@node(
    label="Bench Dispatch",
    description="FROZEN: control node with no data ports, for measuring _execute dispatch overhead.",
    menu="testing/benchmark",
    search_tags=["benchmark", "frozen", "bare", "dispatch"],
    node_type=NodeType.CONTROL,
)
class BenchDispatchNode(BaseNode):
    """EXEC inlet `exec_in` and outlet `exec_out`; the worker does nothing and returns None."""

    def init(self):
        self.add(EXEC.as_inlet("exec_in"))
        self.add(EXEC.as_outlet("exec_out"))

    def worker(self, context: ExecutionContext) -> str | None:
        return None
