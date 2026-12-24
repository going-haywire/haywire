"""MenuWidget with ``show_value``: a value that is not an option is listed only while it is the value.

The expected values are the widget's docstring: such a value is shown as an extra option of this
widget only, for as long as it is the value; once the value changes, the extra option leaves the
list. ``show_value`` is ignored with ``new_value_mode``. The Menu node's card, which sets it, is
checked in ``tests/ui/skin/test_widget_node_skin.py`` (#639).
"""

from __future__ import annotations

from typing import Any

import pytest
from nicegui import ui
from nicegui.testing import User

from haywire.barn.builtin.widgets.basic_widgets import MenuWidget
from tests.ui.widget.on_page import draw, only, send
from tests.ui.widget.test_menu_widget_options import menu_port

pytestmark = [pytest.mark.unit, pytest.mark.anyio]


async def _menu(user: User, properties: dict[str, Any], value: str) -> tuple[Any, ui.select]:
    port = menu_port(properties)
    port.set_value(value)
    widget = await draw(user, lambda: MenuWidget(port))
    return port, only(widget, ui.select)


def _shown(select: ui.select) -> str | None:
    """The item the browser shows in ``select``: the label of its model value, ``None`` when empty."""
    model = select.props["model-value"]
    return None if model is None else model["label"]


async def test_dict_options_list_the_value_under_its_own_label_while_it_is_the_value(user: User) -> None:
    port, select = await _menu(user, {"options": {"a": "A", "b": "B"}, "show_value": True}, "x")
    assert _shown(select) == "x"

    port.set_value("a")

    assert select.options == {"a": "A", "b": "B"}
    assert _shown(select) == "A"


async def test_a_value_a_refresh_drops_from_the_options_leaves_the_list_once_the_value_changes(
    user: User,
) -> None:
    """The refresh keeps the current value listed; that entry goes like any other listed value."""
    found = ["a", "b"]
    port, select = await _menu(user, {"options": lambda: list(found), "show_value": True}, "a")
    found.remove("a")
    send(user, select, "popup-show")  # what Quasar sends when the user opens the dropdown
    assert select.options == ["b", "a"]

    port.set_value("b")

    assert select.options == ["b"]


async def test_a_listed_value_a_refresh_brings_as_an_option_stays_once_the_value_changes(user: User) -> None:
    found = ["a", "b"]
    port, select = await _menu(user, {"options": lambda: list(found), "show_value": True}, "x")
    found.append("x")
    send(user, select, "popup-show")

    port.set_value("a")

    assert select.options == ["a", "b", "x"]


async def test_with_new_value_mode_a_value_a_refresh_kept_stays_listed(user: User) -> None:
    """``show_value`` is ignored: the entry stays, as every value ``new_value_mode`` lists does."""
    found = ["a", "b"]
    properties = {"options": lambda: list(found), "show_value": True, "new_value_mode": "add-unique"}
    port, select = await _menu(user, properties, "a")
    found.remove("a")
    send(user, select, "popup-show")

    port.set_value("b")

    assert select.options == ["b", "a"]
