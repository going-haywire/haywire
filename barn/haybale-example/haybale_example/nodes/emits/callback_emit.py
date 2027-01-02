from __future__ import annotations

import logging

from haywire.api import (
    BOOL,
    CALLBACK,
    EXEC,
    FLOAT,
    STRING,
    BacklogSettings,
    BaseNode,
    ExecutionContext,
    NodeType,
    TextWidget,
    ToggleWidget,
    bag,
    node,
)

logger = logging.getLogger(__name__)


# --8<-- [start:callback_emit_node]
@node(
    label="Callback Emit",
    description="Emits a callback to trigger event nodes in other flows",
    menu="examples/emit/callback",
    search_tags=["callback", "emit", "trigger", "event"],
    node_type=NodeType.CONTROL,
)
class CallbackEmitNode(BaseNode):
    """Emits a callback to trigger event nodes in other flows.

    Inputs:
        execute: Control flow in
        callback_name: Name of callback to emit
        payload: Data to send with callback

    Outputs:
        exec: Control flow out

    Listeners set to Pooled share each emit; Backlog Size emits wait while all are busy.
    """

    backlog = bag(BacklogSettings)

    def init(self):
        from haybale_core.types import POOLED

        # Control input
        self.add(
            EXEC.as_inlet(
                "execute", label="Execute", description="Emits the callback with Payload, then fires Then"
            )
        )

        # Config for callback name
        with self.fold(
            "Custom Name",
            default=False,
            on_change="redraw",
            description="Open to emit to a callback name instead of the Trigger edges",
        ):
            # Config for callback name
            self.add(
                STRING.as_config(
                    "custom_callback_name",
                    default="my_callback",
                    label="Callback Name",
                    description="Name to emit to while Custom Name is open",
                    widget=TextWidget.config(),
                )
            )

        self.add(
            BOOL.as_inlet(
                "sequential_mode",
                label="Sequential",
                description="Emit to one Trigger edge per run, in turn, instead of to all",
                default=False,
                widget=ToggleWidget.config(),
            )
        )

        self.add(
            FLOAT.as_inlet(
                "payload",
                use_mode="optional",
                label="Payload",
                description="Number sent with the callback, under the key value",
            )
        )

        self.add(
            POOLED[CALLBACK].as_inlet(
                "edge_callback",
                label="Trigger",
                description="Connect the Listen outlet of each Callback Event to run",
                on_change="printout",
            )
        )

        # Control output
        self.add(EXEC.as_outlet("exec", label="Then", description="Fires once the callback is emitted"))

    def post_init(self):
        self.callback_index = 0

    def redraw(self, *args, **kwargs) -> None:
        """Request a redraw of the node in the UI."""
        self.wrapper.redraw()

    def printout(self, port, new_value):
        self.callback_index = 0
        logger.info(f"Edge Callback changed to: {new_value}")

    def worker(
        self,
        context: ExecutionContext,
        custom_name: bool,
        sequential_mode: bool,
        edge_callbacks: dict,
        custom_callback_name: str,
        payload: float,
    ) -> str | None:
        payload_dict = {"value": payload}
        if custom_name:
            context.emit_callback(event_name=custom_callback_name, payload=payload_dict)
        else:
            if sequential_mode:
                # Sequential: emit to one callback, rotating through them
                edge_callback = list(edge_callbacks.values())[self.callback_index]
                self.callback_index = (self.callback_index + 1) % len(edge_callbacks)
                context.emit_callback(event_name=edge_callback, payload=payload_dict)
            else:
                # Non-sequential: one emit to all callbacks, so pooled listeners share it
                context.emit_callback(
                    event_name=list(edge_callbacks.values()), payload=payload_dict, backlog=self.backlog
                )

        return "exec"


# --8<-- [end:callback_emit_node]
