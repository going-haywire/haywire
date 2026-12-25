"""A widget's cleanup stops its bound elements' edits from reaching the model (#618).

NiceGUI 4 has no public way to take a listener off an element, so a binding's listener
stays on its element until the element is deleted. Cleanup must leave it inert.
"""

from __future__ import annotations

import pytest
from nicegui.testing import User

from haywire.barn.builtin.widgets.basic_widgets import NumberWidget
from haywire.ui.components.number.drag import NumberDrag
from tests.ui.widget._sync_fixtures import make_float_port
from tests.ui.widget.on_page import draw, only, send

pytestmark = [pytest.mark.unit, pytest.mark.anyio]


async def test_an_edit_after_cleanup_leaves_the_model_alone(user: User) -> None:
    port = make_float_port()
    widget = await draw(user, lambda: NumberWidget(port))
    drag = only(widget, NumberDrag)
    send(user, drag, "update:modelValue", 5.0)
    assert port.get_value() == 5.0  # the edit path writes while the widget is live

    widget.cleanup()  # the element stays on the page
    send(user, drag, "update:modelValue", 9.0)

    assert port.get_value() == 5.0
