"""A widget's cleanup is tied to its own element, not to the page.

A card redraw renders new widgets and cleans up the old ones; a page-level
``client.on_delete`` entry per render was never removed, so every redraw kept
the old widgets alive until the tab closed.
"""

from __future__ import annotations

import pytest
from nicegui.testing import User

from haywire.barn.builtin.types import STRING
from haywire.barn.builtin.widgets.annotation_text_widget import AnnotationTextWidget
from haywire.core.types.enums import PortType
from haywire.core.types.port import DataPort
from tests.ui.widget.on_page import draw

pytestmark = [pytest.mark.unit, pytest.mark.anyio]


def _port() -> DataPort:
    return DataPort(
        registry_id="text",
        registry_key=STRING.class_identity.registry_key,
        label="Text",
        id="text",
        type_cls=STRING,
        port_type=PortType.CONFIG,
    )


async def test_redrawing_widgets_adds_nothing_to_the_page(user: User) -> None:
    port = _port()
    first = await draw(user, lambda: AnnotationTextWidget(port))
    client = first.ui_element.client
    before = len(client.delete_handlers)

    with first.ui_element:
        for _ in range(5):  # a card redrawn five times
            redrawn = AnnotationTextWidget(port)
            redrawn.render()
            redrawn.cleanup()

    assert len(client.delete_handlers) == before


async def test_removing_the_element_releases_the_widget(user: User) -> None:
    """Released, the widget no longer listens to the value: nothing of it outlives its element."""
    port = _port()
    listening = port.data.on_changed.handler_size
    widget = await draw(user, lambda: AnnotationTextWidget(port))
    assert port.data.on_changed.handler_size == listening + 1

    with widget.ui_element.client:
        widget.ui_element.delete()

    assert port.data.on_changed.handler_size == listening
    assert widget.ui_element is None
