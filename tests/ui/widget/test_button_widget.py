"""ButtonWidget: a click writes true; the button shows pending while the value is true (its docstring)."""

from __future__ import annotations

import pytest
from nicegui import ui
from nicegui.testing import User

from haywire.barn.builtin.types import BOOL
from haywire.barn.builtin.widgets import ButtonWidget
from haywire.core.types.enums import PortType
from haywire.core.types.port import DataPort
from tests.ui.widget.on_page import click, draw, only

pytestmark = [pytest.mark.unit, pytest.mark.anyio]


def _port() -> DataPort:
    return DataPort(
        registry_id="run",
        registry_key=BOOL.class_identity.registry_key,
        label="Run",
        id="run",
        type_cls=BOOL,
        port_type=PortType.CONFIG,
        default={"value": False},
    )


async def test_a_click_writes_true(user: User) -> None:
    port = _port()
    widget = await draw(user, lambda: ButtonWidget(port))

    click(user, only(widget, ui.button))

    assert port.get_value() is True


async def test_the_button_shows_pending_while_the_value_is_true(user: User) -> None:
    port = _port()
    widget = await draw(user, lambda: ButtonWidget(port))
    button = only(widget, ui.button)
    assert "loading" not in button.props

    port.set_value(True)
    assert button.props.get("loading") is True

    port.set_value(False)
    assert "loading" not in button.props


async def test_a_click_the_port_refuses_changes_nothing(user: User) -> None:
    """An edge's value stands in front of the own value, so the click's write is refused."""
    port = _port()
    port.data.set_value(False, source_id="e1")  # as an edge delivers its value
    widget = await draw(user, lambda: ButtonWidget(port))
    button = only(widget, ui.button)

    click(user, button)

    assert port.data.get_own_value() is False
    assert "loading" not in button.props
