"""A widget listens to its value once, however often it is rendered, and stops on cleanup.

``BaseWidget.render`` activates its bindings exactly once: a second
subscription would redraw the view twice per change, and one left after cleanup keeps the
widget alive and drawing into a deleted element.
"""

from __future__ import annotations

import pytest
from nicegui.testing import User

from haywire.barn.builtin.widgets.basic_widgets import NumberWidget
from haywire.ui.components.number.drag import NumberDrag
from tests.ui.widget._sync_fixtures import make_float_port
from tests.ui.widget.on_page import draw, only

pytestmark = [pytest.mark.unit, pytest.mark.anyio]


async def test_rendering_listens_once_and_cleanup_stops_listening(user: User) -> None:
    port = make_float_port()
    before = port.data.on_changed.handler_size
    widget = await draw(user, lambda: NumberWidget(port))
    assert port.data.on_changed.handler_size == before + 1

    widget.cleanup()

    assert port.data.on_changed.handler_size == before


async def test_a_second_render_adds_no_listener_and_returns_the_same_element(user: User) -> None:
    port = make_float_port()
    widget = await draw(user, lambda: NumberWidget(port))
    listening = port.data.on_changed.handler_size
    drag = only(widget, NumberDrag)

    assert widget.render() is drag

    assert port.data.on_changed.handler_size == listening


async def test_a_cleaned_up_widget_is_not_rendered_again(user: User) -> None:
    widget = await draw(user, lambda: NumberWidget(make_float_port()))
    widget.cleanup()

    assert user.client is not None
    with user.client, pytest.raises(RuntimeError, match="cleanup"):
        widget.render()
