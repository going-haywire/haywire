"""Control Switch Node.

Routes control flow to its True or False outlet by comparing two values.
"""

from __future__ import annotations

import operator

from haywire.api import (
    EXEC,
    FLOAT,
    INT,
    STRING,
    BaseNode,
    ExecutionContext,
    MenuWidget,
    NodeType,
    NumberWidget,
    node,
)

# Mapping of condition strings to operator functions
OPERATORS = {
    ">": operator.gt,
    ">=": operator.ge,
    "==": operator.eq,
    "<": operator.lt,
    "<=": operator.le,
    "!=": operator.ne,
}


@node(
    label="Control Switch",
    description="Switches control flow based on condition",
    menu="core/control/switch",
    search_tags=["switch", "control", "flow", "event"],
    node_type=NodeType.CONTROL,
)
class ControlSwitchNode(BaseNode):
    """Triggered when execution is switching control flow based on condition."""

    def init(self):
        # Control output

        self.add(
            EXEC.as_inlet(
                "exec", label="Execute", description="Compares Compare with With and fires True or False"
            )
        )

        self.add(
            STRING.as_config(
                "DataType",
                label="Data Type",
                description="Type of the two values compared; changing it rebuilds Compare and With",
                widget=MenuWidget.config(properties={"options": ["int", "float", "string"]}),
                default="int",
                on_change="hb_change",
            )
        )

        self.add(EXEC.as_outlet("true", label="True", description="Fires when the comparison holds"))
        self.add(EXEC.as_outlet("false", label="False", description="Fires when the comparison fails"))

        self.add(
            INT.as_outlet("test", label="Test", description="Not written by the node; it always holds 0")
        )

    def post_init(self):
        self.hb_change()

    def hb_change(self, *args, **kwargs) -> None:
        with self.rejig(exclude=["exec", "true", "false", "DataType", "test"]):
            if self.value("DataType") == "int":
                self.add(
                    STRING.as_config(
                        "condition",
                        label="Condition",
                        description="How Compare is tested against With",
                        widget=MenuWidget.config(properties={"options": [">", ">=", "==", "<", "<=", "!="]}),
                        default="==",
                    )
                )
                self.add(
                    INT.as_inlet(
                        "compare",
                        label="Compare",
                        description="The value tested",
                        widget=NumberWidget.config(),
                    )
                )
                self.add(
                    INT.as_inlet(
                        "with",
                        label="With",
                        description="The value Compare is tested against",
                        widget=NumberWidget.config(),
                    )
                )
            elif self.value("DataType") == "float":
                self.add(
                    STRING.as_config(
                        "condition",
                        label="Condition",
                        description="How Compare is tested against With",
                        widget=MenuWidget.config(properties={"options": [">", ">=", "==", "<", "<=", "!="]}),
                        default="==",
                    )
                )
                self.add(
                    FLOAT.as_inlet(
                        "compare",
                        label="Compare",
                        description="The value tested",
                        widget=NumberWidget.config(),
                    )
                )
                self.add(
                    FLOAT.as_inlet(
                        "with",
                        label="With",
                        description="The value Compare is tested against",
                        widget=NumberWidget.config(),
                    )
                )
            else:  # string
                self.add(
                    STRING.as_config(
                        "condition",
                        label="Condition",
                        description="Whether Compare must equal With or differ from it",
                        widget=MenuWidget.config(properties={"options": ["==", "!="]}),
                        default="==",
                    )
                )
                self.add(
                    STRING.as_inlet("compare", label="Compare", description="The text tested", default="")
                )
                self.add(
                    STRING.as_inlet(
                        "with", label="With", description="The text Compare is tested against", default=""
                    )
                )

    def worker(self, context: ExecutionContext, condition: str) -> str | None:
        data = self.value("compare")
        target = self.value("with")
        condition_str = self.value("condition")

        # Get the operator function and apply it
        op_func = OPERATORS.get(condition_str, operator.eq)
        result = op_func(data, target)

        # self.out('test', data)

        return "true" if result else "false"
