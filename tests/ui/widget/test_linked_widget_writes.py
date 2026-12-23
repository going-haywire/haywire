"""A widget on a linked inlet shows the linked value and refuses edits; the view snaps back.

``BaseWidget.accepts_write``: false while an edge's value stands in front of the own value.
"""

from __future__ import annotations

import pytest
from nicegui.testing import User

from haywire.barn.builtin.widgets.basic_widgets import NumberWidget
from haywire.core.types.port import DataPort
from haywire.ui.components.number.drag import NumberDrag
from tests.ui.widget._sync_fixtures import make_float_port
from tests.ui.widget.on_page import draw, only, send

pytestmark = [pytest.mark.unit, pytest.mark.anyio]


async def _linked(user: User) -> tuple[DataPort, NumberDrag]:
    port = make_float_port()
    widget = await draw(user, lambda: NumberWidget(port))
    port.set_value(4.0, edge_id="e1")  # an edge delivers its value
    return port, only(widget, NumberDrag)


async def test_the_view_shows_the_linked_value(user: User) -> None:
    _port, drag = await _linked(user)

    assert drag.value == 4.0


async def test_an_edit_in_the_view_is_refused_and_the_view_snaps_back(user: User) -> None:
    port, drag = await _linked(user)

    send(user, drag, "update:modelValue", 9.0)

    assert port.data.get_own_value() == 0.0
    assert port.get_value() == 4.0
    assert drag.value == 4.0
