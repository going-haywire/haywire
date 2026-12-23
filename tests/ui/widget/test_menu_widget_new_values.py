"""MenuWidget with ``new_value_mode``: typed values are kept, the declared options never change.

The expected values are the widget's docstring: a value that is not an option, typed or loaded,
is shown as an extra option of this widget only.
"""

from __future__ import annotations

from typing import Any

import pytest
from nicegui import ui
from nicegui.testing import User

from haywire.barn.builtin.types import STRING
from haywire.barn.builtin.widgets.basic_widgets import MenuWidget
from haywire.core.types.enums import PortType
from haywire.core.types.port import DataPort
from tests.ui.widget.on_page import draw, only, send

pytestmark = [pytest.mark.unit, pytest.mark.anyio]

OPTIONS = ["auto", "cpu", "cu126"]


def _port(properties: dict[str, Any], value: str = "auto") -> DataPort:
    port = DataPort(
        registry_id="string",
        registry_key=STRING.class_identity.registry_key,
        label="Device",
        id="device",
        type_cls=STRING,
        port_type=PortType.INLET,
        widget_config={"properties": properties},
    )
    port.set_value(value)
    return port


async def _menu(user: User, port: DataPort) -> ui.select:
    widget = await draw(user, lambda: MenuWidget(port))
    return only(widget, ui.select)


async def test_new_value_mode_lets_the_user_type(user: User) -> None:
    select = await _menu(user, _port({"options": OPTIONS, "new_value_mode": "add-unique"}))

    assert select.props["new-value-mode"] == "add-unique"
    assert select.props["use-input"] is True


async def test_a_typed_value_is_stored_and_the_declared_options_stay_unchanged(user: User) -> None:
    port = _port({"options": list(OPTIONS), "new_value_mode": "add-unique"})
    select = await _menu(user, port)

    send(user, select, "update:modelValue", "cu124")  # Quasar sends the bare text on Enter

    assert port.get_value() == "cu124"
    assert select.value == "cu124"
    assert "cu124" in select.options
    assert port.widget_config["properties"]["options"] == OPTIONS


async def test_a_stored_value_that_is_not_an_option_is_shown(user: User) -> None:
    port = _port({"options": list(OPTIONS), "new_value_mode": "add-unique"}, "rocm6.4")
    select = await _menu(user, port)

    assert select.value == "rocm6.4"
    assert select.options == [*OPTIONS, "rocm6.4"]
    assert port.widget_config["properties"]["options"] == OPTIONS


async def test_a_change_to_a_value_that_is_not_an_option_is_shown(user: User) -> None:
    port = _port({"options": list(OPTIONS), "new_value_mode": "add-unique"})
    select = await _menu(user, port)

    port.set_value("xpu")  # undo, paste, a write from elsewhere

    assert select.value == "xpu"
    assert "xpu" in select.options
    assert port.widget_config["properties"]["options"] == OPTIONS


async def test_a_value_that_is_an_option_is_listed_once(user: User) -> None:
    port = _port({"options": list(OPTIONS), "new_value_mode": "add-unique"})
    select = await _menu(user, port)

    port.set_value("cpu")

    assert select.options == OPTIONS


async def test_dict_options_get_the_value_as_its_own_label(user: User) -> None:
    port = _port({"options": {"auto": "Auto"}, "new_value_mode": "add-unique"}, "cpu")
    select = await _menu(user, port)

    assert select.options == {"auto": "Auto", "cpu": "cpu"}
    assert port.widget_config["properties"]["options"] == {"auto": "Auto"}


async def test_without_new_value_mode_the_options_are_left_alone(user: User) -> None:
    select = await _menu(user, _port({"options": list(OPTIONS)}, "other"))

    assert select.options == OPTIONS
    assert "new-value-mode" not in select.props
