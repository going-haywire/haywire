"""FROZEN benchmark node — DO NOT EDIT.

Used by ``graph_data_chain_*`` and ``graph_loop_half_failing`` (see
``benchmarks/cases.py``): the control node whose localized data flow the benchmarks
evaluate. Editing it shifts the baseline; add a new frozen node instead.
"""

from __future__ import annotations

from haywire.api import EXEC, FLOAT, BaseNode, ExecutionContext, NodeType, node


@node(
    label="Bench Control Sink",
    description="FROZEN: control node with one data inlet, ending the branch.",
    menu="testing/benchmark",
    search_tags=["benchmark", "frozen", "control", "sink"],
    node_type=NodeType.CONTROL,
)
class BenchControlSinkNode(BaseNode):
    """EXEC inlet `exec_in`, FLOAT data inlet `x` and EXEC outlet `exec_out`; the worker ends the branch."""

    def init(self):
        self.add(EXEC.as_inlet("exec_in"))
        self.add(FLOAT.as_inlet("x", default=0.0))
        self.add(EXEC.as_outlet("exec_out"))

    def worker(self, context: ExecutionContext, x: float) -> str | None:
        return None
