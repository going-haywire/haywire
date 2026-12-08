"""ProgressWidget: an empty bar while idle, a sweep while busy without a fraction, a fill with one."""

from __future__ import annotations

import pytest
from nicegui import ui

from haywire.barn.builtin.types import PROGRESS
from haywire.barn.builtin.widgets.progress_widget import ProgressWidget
from haywire.core.types.enums import PortType
from haywire.core.types.port import DataPort

pytestmark = pytest.mark.unit


def _port() -> DataPort:
    return DataPort(
        registry_id="progress",
        registry_key=PROGRESS.class_identity.registry_key,
        label="Progress",
        id="progress",
        type_cls=PROGRESS,
        port_type=PortType.CONFIG,
    )


def _render(port: DataPort) -> tuple[ProgressWidget, ui.element]:
    widget = ProgressWidget(port)
    return widget, widget.render()


def test_busy_without_fraction_sweeps(nicegui_slot_context) -> None:
    port = _port()
    widget, root = _render(port)

    port.set_value(PROGRESS(active=True, label="inferring"))

    assert root._props["data-hw-progress"] == "busy"
    assert "hw-progress-sweep" in widget._fill._classes
    assert widget._label.text == "inferring"
