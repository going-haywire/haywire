"""Run Button — a button on the card that triggers Tick Event flows in a running graph."""

from __future__ import annotations

import threading
import time
from typing import Any

from haywire.api import (
    BOOL,
    BUTTON_WIDGET,
    CALLBACK,
    EXEC,
    BacklogSettings,
    BaseNode,
    ExecutionContext,
    NodeSettings,
    NodeType,
    PortType,
    Promotable,
    bag,
    node,
    setting,
    subscribe,
)


@node(
    label="Run Button",
    description="A button on the card that triggers connected Tick Event flows while the graph runs",
    menu="core/emit",
    search_tags=["run", "button", "trigger", "press", "batch", "emit"],
    node_type=NodeType.CONTROL,
)
class RunButtonNode(BaseNode):
    """A button on the card that triggers connected Tick Event flows while the graph runs.

    Wire `Begin Play` to `Start`, and the `Listen` outlet of each Tick Event to
    `Trigger`. Every press of *Run* then starts each connected Tick Event's flow
    once; the Tick Event's *Delta Time* is the time since the previous press.

    ```text
    Begin Play → Start                 Tick Event.Listen → Trigger
                                       Tick Event → For Each File → …
    ```

    The button works from *Start* until *Stop* or until the graph stops. A press
    made while the graph is stopped shows as pending and is cleared when the graph
    starts again.

    Tick Events set to *Pooled* share the presses: the next free one runs each press,
    and *Backlog Size* presses wait while all are busy (*When Full* decides the rest).
    """

    backlog = bag(BacklogSettings)

    class button(NodeSettings):
        run = setting[BOOL](
            False,
            label="Run",
            description="Press to trigger the connected flows once",
            promotable=Promotable.CONFIG,
            promote_default=PortType.CONFIG,
            widget={"key": BUTTON_WIDGET, "config": {"properties": {"text": "Run", "icon": "play_arrow"}}},
        )

    def init(self) -> None:
        from haybale_core.types import POOLED

        self.add(EXEC.as_inlet("start", label="Start", description="Enables the button"))
        self.add(EXEC.as_inlet("stop", label="Stop", description="Disables the button"))
        self.add(
            POOLED[CALLBACK].as_inlet(
                "callbacks",
                label="Trigger",
                description="Tick Event Listen outlets whose flows a press triggers",
            )
        )
        self.add(EXEC.as_outlet("started", label="Started", description="Runs after Start"))
        self.add(EXEC.as_outlet("stopped", label="Stopped", description="Runs after Stop"))

    def post_init(self) -> None:
        self._lock = threading.Lock()
        self._context: ExecutionContext | None = None
        self._last_emit: float | None = None
        subscribe(self._settings, "run", self._on_run_changed)

    @property
    def _settings(self) -> Any:
        return self.button

    def on_shutdown(self, context: ExecutionContext) -> None:
        """Disarm the button when the graph stops."""
        self._context = None

    def worker(self, context: ExecutionContext) -> str | None:
        if context.control_pin == "start":
            with self._lock:
                self._settings.run = False
                self._last_emit = None
                self._context = context
            return "started"
        if context.control_pin == "stop":
            with self._lock:
                armed, self._context = self._context is not None, None
            return "stopped" if armed else None
        return None

    def _on_run_changed(self, value: Any, _old: Any) -> None:
        if value is not True:
            return
        with self._lock:
            context = self._context
            if context is None:
                return  # not running: the press stays pending until Start clears it
            now = time.monotonic()
            delta = 0.0 if self._last_emit is None else now - self._last_emit
            self._last_emit = now
        names = list(self.value("callbacks").values())
        context.emit_callback(event_name=names, payload={"delta_time": delta}, backlog=self.backlog)
        # Released after this write is done, on the validation thread (ADR 0064).
        self.post_value("button.run", False)
