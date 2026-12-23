"""MenuWidget shows the ``options`` its config names: a list, a dict, or a callable returning either.

The expected values are the widget's docstring: a callable is invoked at ``build()``, not when
the config is written; with no options the menu is empty.
"""

from __future__ import annotations

from typing import Any

import pytest
from nicegui import ui
from nicegui.testing import User

from haywire.barn.builtin.types import STRING
from haywire.barn.builtin.widgets.basic_widgets import MenuWidget
from haywire.core.types.enums import PortOrigin, PortType
from haywire.core.types.port import DataPort
from tests.ui.widget.on_page import draw, only

pytestmark = [pytest.mark.unit, pytest.mark.anyio]


def menu_port(properties: dict[str, Any]) -> DataPort:
    """A STRING port whose widget config has ``properties``.

    ``PortOrigin.PROMOTED``: a plain port refuses a ``widget_config`` it cannot save, such as a
    live callable; a promoted port's config is never saved (it comes from its setting).
    """
    return DataPort(
        registry_id="string",
        registry_key=STRING.class_identity.registry_key,
        label="S",
        id="choice",
        type_cls=STRING,
        port_type=PortType.INLET,
        widget_config={"properties": properties},
        origin=PortOrigin.PROMOTED,
    )


@pytest.mark.parametrize(
    ("options", "shown"),
    [
        (["Low", "Medium", "High"], ["Low", "Medium", "High"]),
        ({0: "Off", 1: "On"}, {0: "Off", 1: "On"}),
        (lambda: ["a", "b", "c"], ["a", "b", "c"]),
        (lambda: {"1": "One", "2": "Two"}, {"1": "One", "2": "Two"}),
    ],
    ids=["list", "dict", "callable-list", "callable-dict"],
)
async def test_the_menu_shows_the_options(user: User, options: Any, shown: Any) -> None:
    widget = await draw(user, lambda: MenuWidget(menu_port({"options": options})))

    assert only(widget, ui.select).options == shown


async def test_without_options_the_menu_is_empty(user: User) -> None:
    widget = await draw(user, lambda: MenuWidget(menu_port({})))

    assert only(widget, ui.select).options == []


async def test_a_callable_is_called_when_the_menu_is_drawn_not_before(user: User) -> None:
    calls: list[int] = []

    def options() -> list[str]:
        calls.append(1)
        return ["option1", "option2"]

    port = menu_port({"options": options})
    widget_made = MenuWidget(port)
    assert calls == []

    widget = await draw(user, lambda: widget_made)

    assert calls == [1]
    assert only(widget, ui.select).options == ["option1", "option2"]
