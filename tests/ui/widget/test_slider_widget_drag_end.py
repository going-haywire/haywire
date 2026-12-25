"""SliderWidget writes the browser's updates and the value a drag ends on, and nothing else.

``ui.slider`` updates its own ``value`` through a 50 ms throttle, so during a fast
drag a per-event read of ``value`` lags the thumb and the last position can be
lost. Quasar's ``change`` event, sent once when the drag ends, carries the final
value. The browser-tier tests are in ``tests/ui/harness/test_widget_nodes.py``.
"""

from __future__ import annotations

from typing import Any

import pytest
from nicegui import ui
from nicegui.testing import User

from haywire.barn.builtin.types import FLOAT, INT
from haywire.barn.builtin.widgets import SliderWidget
from haywire.core.types.enums import PortType
from haywire.core.types.port import DataPort
from tests.ui.widget.on_page import draw, only, send

pytestmark = [pytest.mark.unit, pytest.mark.anyio]


def _port(type_cls: Any, value: Any) -> DataPort:
    port = DataPort(
        registry_id="slider",
        registry_key=type_cls.class_identity.registry_key,
        label="Slider",
        id="slider",
        type_cls=type_cls,
        port_type=PortType.INLET,
        widget_config={"properties": {"min": 0, "max": 10, "step": 1}},
    )
    port.set_value(value)
    return port


async def test_the_drag_end_value_reaches_the_port_while_the_slider_lags(user: User) -> None:
    port = _port(FLOAT, 2.0)
    widget = await draw(user, lambda: SliderWidget(port))
    slider = only(widget, ui.slider)

    send(user, slider, "change", 9.0)  # the throttled update has not reached the slider yet

    assert slider.value == 9.0
    assert port.get_value() == 9.0


async def test_an_int_slider_stores_an_int(user: User) -> None:
    port = _port(INT, 2)
    widget = await draw(user, lambda: SliderWidget(port))

    send(user, only(widget, ui.slider), "change", 7.0)

    assert port.get_value() == 7
    assert type(port.get_value()) is int


async def test_a_browser_update_reaches_the_port(user: User) -> None:
    port = _port(FLOAT, 2.0)
    widget = await draw(user, lambda: SliderWidget(port))

    send(user, only(widget, ui.slider), "update:modelValue", 6.0)

    assert port.get_value() == 6.0


async def test_a_value_beyond_the_range_is_shown_at_the_end_and_kept(user: User) -> None:
    """The slider clamps what it shows; drawing it writes nothing to the port."""
    port = _port(FLOAT, 20.0)
    widget = await draw(user, lambda: SliderWidget(port))

    assert only(widget, ui.slider).value == 10
    assert port.get_value() == 20.0
