"""TextWidget's commit mode: the value is written on Enter or blur, never per keystroke (its docstring).

The browser half (the real Enter and blur events) is in ``tests/ui/harness/test_list_widget.py``.
"""

from __future__ import annotations

import pytest
from nicegui import ui
from nicegui.testing import User

from haywire.barn.builtin.types import STRING
from haywire.barn.builtin.widgets import TextWidget
from haywire.core.types.enums import PortType
from haywire.core.types.port import DataPort
from tests.ui.widget.on_page import draw, only, send, type_text

pytestmark = [pytest.mark.unit, pytest.mark.anyio]


def _port(*, commit: bool) -> DataPort:
    return DataPort(
        registry_id="text",
        registry_key=STRING.class_identity.registry_key,
        label="Text",
        id="text",
        type_cls=STRING,
        port_type=PortType.INLET,
        widget_config={"properties": {"commit": True}} if commit else {},
    )


async def _typed(user: User, port: DataPort, text: str) -> ui.input:
    widget = await draw(user, lambda: TextWidget(port))
    field = only(widget, ui.input)
    type_text(user, field, text)
    return field


async def test_without_commit_each_keystroke_is_written(user: User) -> None:
    port = _port(commit=False)

    await _typed(user, port, "ab")

    assert port.get_value() == "ab"


@pytest.mark.parametrize("event", ["keydown.enter", "blur", "hw-commit"])  # hw-commit: the save key's
async def test_in_commit_mode_typing_writes_nothing_until_a_commit(user: User, event: str) -> None:
    port = _port(commit=True)
    field = await _typed(user, port, "abc")
    assert port.get_value() == ""

    send(user, field, event)

    assert port.get_value() == "abc"


async def test_a_commit_equal_to_the_value_writes_nothing(user: User) -> None:
    port = _port(commit=True)
    field = await _typed(user, port, "abc")
    send(user, field, "keydown.enter")
    writes: list[object] = []
    port.data.on_changed += writes.append

    send(user, field, "blur")

    assert writes == []


async def test_commit_mode_still_shows_a_change_of_the_value(user: User) -> None:
    port = _port(commit=True)
    widget = await draw(user, lambda: TextWidget(port))

    port.set_value("zz")

    assert only(widget, ui.input).value == "zz"
