"""NumberWidget on an INT port shows no decimal point and steps by one (its docstring).

NumberDrag's own "auto" precision (-1) derives decimal places from ``step`` alone, so a bare
INT port (default step 0.1) would show "5.0", and an arrow press would emit 14.1, which the INT
field truncates back to 14. The drag itself runs in the browser; the server sends it these props.
"""

from __future__ import annotations

from typing import Any

import pytest
from nicegui.testing import User

from haywire.barn.builtin.types import FLOAT, INT
from haywire.barn.builtin.widgets.basic_widgets import NumberWidget
from haywire.core.types.enums import PortType
from haywire.core.types.port import DataPort
from haywire.ui.components.number.drag import NumberDrag
from tests.ui.widget.on_page import draw, only, send

pytestmark = [pytest.mark.unit, pytest.mark.anyio]


def _port(type_cls: Any, properties: dict[str, Any] | None = None) -> DataPort:
    return DataPort(
        registry_id="n",
        registry_key=type_cls.class_identity.registry_key,
        label="N",
        id="v",
        type_cls=type_cls,
        port_type=PortType.INLET,
        widget_config={"properties": properties} if properties else {},
    )


@pytest.mark.parametrize(
    ("type_cls", "properties", "precision", "step"),
    [
        (INT, None, 0, 1),  # whole numbers
        (FLOAT, None, -1, 0.1),  # NumberDrag's own auto precision and step
        (INT, {"precision": 2, "step": 5}, 2, 5),  # what the caller configured wins
    ],
)
async def test_the_drag_shows_and_steps_as_the_port_type_and_config_say(
    user: User, type_cls: Any, properties: dict[str, Any] | None, precision: int, step: float
) -> None:
    widget = await draw(user, lambda: NumberWidget(_port(type_cls, properties)))

    drag = only(widget, NumberDrag)
    assert drag.props["precision"] == precision
    assert drag.props["step"] == step


async def test_a_dragged_value_on_an_int_port_is_stored_whole(user: User) -> None:
    port = _port(INT)
    widget = await draw(user, lambda: NumberWidget(port))

    send(user, only(widget, NumberDrag), "update:modelValue", 15.0)

    assert port.get_value() == 15
    assert type(port.get_value()) is int
