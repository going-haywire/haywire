"""KnobWidget, the widget canon's example: its config reaches the knob; knob and port follow each other."""

from __future__ import annotations

from collections.abc import AsyncGenerator

import pytest
from nicegui import ui
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from haybale_example.widgets.knob_widget import KnobWidget
from haywire.barn.builtin.types import FLOAT
from haywire.core.types.enums import PortType
from haywire.core.types.port import DataPort

pytestmark = pytest.mark.unit

_CONFIG = KnobWidget.config(properties={"min": 0, "max": 360, "step": 1, "color": "teal"})


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def user() -> AsyncGenerator[User, None]:
    async with user_simulation() as u:
        yield u


def _port() -> DataPort:
    return DataPort(
        registry_id="angle",
        registry_key=FLOAT.class_identity.registry_key,
        label="Angle",
        id="angle",
        type_cls=FLOAT,
        port_type=PortType.CONFIG,
        widget_config=_CONFIG["config"],
    )


async def _render(user: User, port: DataPort) -> ui.knob:
    holder: dict[str, KnobWidget] = {}

    @ui.page("/")
    def page() -> None:
        holder["widget"] = KnobWidget(port)
        holder["widget"].render()

    await user.open("/")
    knob = holder["widget"].ui_element
    assert isinstance(knob, ui.knob)
    return knob


def test_config_names_the_widget_and_carries_its_properties():
    assert _CONFIG["key"] == "haybale-example:widget:KnobWidget"
    assert _CONFIG["config"]["properties"]["max"] == 360


@pytest.mark.anyio
async def test_the_properties_reach_the_knob(user: User) -> None:
    knob = await _render(user, _port())

    assert (knob.props["min"], knob.props["max"], knob.props["step"]) == (0, 360, 1)
    assert knob.props["color"] == "teal"


@pytest.mark.anyio
async def test_the_knob_follows_the_port(user: User) -> None:
    port = _port()
    knob = await _render(user, port)

    port.set_value(90.0)

    assert knob.value == 90.0


@pytest.mark.anyio
async def test_turning_the_knob_writes_the_port(user: User) -> None:
    port = _port()
    await _render(user, port)

    user.find(ui.knob).trigger("update:modelValue", 45)

    assert port.get_value() == 45
