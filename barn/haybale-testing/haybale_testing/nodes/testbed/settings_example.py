"""The settings canon's example: a node settings bag, with one field mirroring a library setting."""

from __future__ import annotations

from haybale_testing.settings.testing import TestingSettings
from haywire.api import (
    CHOICES,
    FLOAT,
    BaseNode,
    ExecutionContext,
    NodeSettings,
    NodeType,
    bag,
    node,
    setting,
    shadow,
    subscribe,
)


# --8<-- [start:settings_example_node]
class ScaleSettings(NodeSettings):
    """How the example node scales its input."""

    factor = setting[FLOAT](2.0, min=0.0, max=10.0, label="Factor")
    mode = setting[CHOICES]("multiply", widget_config={"options": ["multiply", "add"]}, label="Mode")
    enabled = shadow(TestingSettings.default_enabled, label="Enabled")


@node(
    label="Settings Example",
    description="Scales a value by its own settings, switched by a library setting",
    menu="testing/testbed",
    node_type=NodeType.DATA,
    hidden=True,
)
class SettingsExampleNode(BaseNode):
    """Scales its input by `factor`, or adds it, while the library's default switch is on."""

    scale = bag(ScaleSettings)

    def init(self):
        self.add(FLOAT.as_inlet("value", default=1.0))
        self.add(FLOAT.as_outlet("result"))

    def post_init(self):
        # A settings write dirties no port: without this the node keeps its last result.
        for field in ("factor", "mode", "enabled"):
            subscribe(self.scale, field, self.hb_on_scale_changed)

    def hb_on_scale_changed(self, _value: object, _old: object) -> None:
        self.run_again()

    def worker(self, context: ExecutionContext, value: float) -> None:
        if not self.scale.enabled:
            self.out("result", value)
        elif self.scale.mode == "add":
            self.out("result", value + self.scale.factor)
        else:
            self.out("result", value * self.scale.factor)


# --8<-- [end:settings_example_node]
