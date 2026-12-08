"""ArrowHeadWidget: None and the common arrows first; More reveals every head."""

from __future__ import annotations

from collections.abc import AsyncGenerator

import pytest
from nicegui import ui
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from haywire.barn.builtin.types import STRING
from haywire.barn.builtin.widgets.arrow_head_widget import ArrowHeadWidget
from haywire.core.types.enums import PortType
from haywire.core.types.port import DataPort


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def user() -> AsyncGenerator[User, None]:
    async with user_simulation() as u:
        yield u


def _port() -> DataPort:
    port = DataPort(
        registry_id="head",
        registry_key=STRING.class_identity.registry_key,
        label="Head",
        id="head",
        type_cls=STRING,
        port_type=PortType.INLET,
    )
    port.set_value("none")
    return port


@pytest.mark.unit
@pytest.mark.anyio
async def test_picking_a_common_head_stores_its_name(user: User) -> None:
    port = _port()

    @ui.page("/")
    def page() -> None:
        ArrowHeadWidget(port).render()

    await user.open("/")
    user.find(marker="arrow-head-open").click()

    assert port.get_value() == "open"


@pytest.mark.unit
@pytest.mark.anyio
async def test_more_reveals_the_rest_of_the_heads(user: User) -> None:
    port = _port()

    @ui.page("/")
    def page() -> None:
        ArrowHeadWidget(port).render()

    await user.open("/")
    await user.should_not_see(marker="arrow-head-zero_or_one")
    user.find(marker="arrow-head-more").click()
    user.find(marker="arrow-head-zero_or_one").click()

    assert port.get_value() == "zero_or_one"
