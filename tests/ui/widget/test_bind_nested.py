"""``bind(element, to="x")``: an element shows and edits one field of a structured value.

What ``BaseWidget.bind`` and ``PropertyBinding._sync_to_model`` promise a library author: an
edit writes a copy of the value with that field changed, never the value in place, and is
refused while an edge's value stands in front of the own value.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pytest
from nicegui import ui
from nicegui.testing import User

from haywire.core.types.base import BaseType
from haywire.core.types.enums import PortType
from haywire.core.types.port import DataPort
from haywire.ui.widget.base import BaseWidget
from tests.ui.widget.on_page import draw, inside, send

pytestmark = [pytest.mark.unit, pytest.mark.anyio]


@dataclass
class _Vec2(BaseType):
    x: float = 0.0
    y: float = 0.0


class _Vec2Widget(BaseWidget):
    """A library author's widget: one number per field, as ``bind``'s own example draws it."""

    def build(self) -> Any:
        with ui.row() as root:
            self.bind(ui.number(label="X"), to="x")
            self.bind(ui.number(label="Y"), to="y")
        return root


def _port(value: _Vec2) -> DataPort:
    port = DataPort(
        registry_id="vec2",
        registry_key="test:type:vec2",
        label="V",
        id="v",
        type_cls=_Vec2,
        port_type=PortType.INLET,
    )
    port.set_value(value)
    return port


async def _numbers(user: User, port: DataPort) -> tuple[ui.number, ui.number]:
    widget = await draw(user, lambda: _Vec2Widget(port))
    x, y = inside(widget, ui.number)
    return x, y


async def test_each_element_shows_its_field_and_follows_a_change(user: User) -> None:
    port = _port(_Vec2(x=1.0, y=2.0))
    x, y = await _numbers(user, port)
    assert (x.value, y.value) == (1.0, 2.0)

    port.set_value(_Vec2(x=7.0, y=9.0))

    assert (x.value, y.value) == (7.0, 9.0)


async def test_an_edit_writes_a_copy_with_only_that_field_changed(user: User) -> None:
    original = _Vec2(x=1.0, y=2.0)
    port = _port(original)
    x, _y = await _numbers(user, port)

    send(user, x, "update:modelValue", 9.0)

    assert port.get_value() == _Vec2(x=9.0, y=2.0)
    assert port.get_value() is not original
    assert original == _Vec2(x=1.0, y=2.0), "the value the model held is not changed in place"


async def test_an_edit_to_the_value_a_field_holds_writes_nothing(user: User) -> None:
    """A characterization test: no page says so; ``_sync_to_model`` returns before the write."""
    port = _port(_Vec2(x=1.0, y=2.0))
    x, _y = await _numbers(user, port)
    writes: list[object] = []
    port.data.on_changed += writes.append

    send(user, x, "update:modelValue", 1.0)

    assert writes == []


async def test_while_linked_the_view_shows_the_linked_value_and_an_edit_is_refused(user: User) -> None:
    port = _port(_Vec2(x=1.0, y=2.0))
    x, _y = await _numbers(user, port)
    port.set_value(_Vec2(x=7.0, y=9.0), edge_id="e1")  # an edge delivers its value
    assert x.value == 7.0

    send(user, x, "update:modelValue", 3.0)

    assert port.data.get_own_value() == _Vec2(x=1.0, y=2.0)
    assert x.value == 7.0
