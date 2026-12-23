"""A widget on a field that holds no own value refuses edits instead of raising.

``DataField.accepts_own_value``: a pooled field keeps only its edges' values, and an ADD slot
holds nothing; ``BaseWidget.accepts_write`` refuses a write to either.
"""

from __future__ import annotations

import pytest
from nicegui.testing import User

from haywire.barn.builtin.types import ADD, FLOAT
from haywire.barn.builtin.widgets.basic_widgets import NumberWidget
from haywire.core.types.enums import PortType
from haywire.core.types.port import DataPort
from haywire.ui.components.number.drag import NumberDrag
from tests.ui.widget.on_page import draw, only, send

pytestmark = pytest.mark.unit


def _port(type_cls) -> DataPort:
    return DataPort(
        registry_id="p",
        registry_key=type_cls.class_identity.registry_key,
        label="P",
        id="p",
        type_cls=type_cls,
        port_type=PortType.INLET,
    )


def _pooled_port() -> DataPort:
    from haybale_core.types import POOLED

    port = _port(POOLED[FLOAT])
    port.set_value(1.5, edge_id="e1")  # an edge delivers its value
    return port


def test_a_pooled_field_and_an_add_slot_hold_no_own_value():
    assert not _pooled_port().data.accepts_own_value()
    assert not _port(ADD).data.accepts_own_value()
    assert _port(FLOAT).data.accepts_own_value()


@pytest.mark.anyio
async def test_an_edit_on_a_pooled_port_is_refused_and_the_view_snaps_back(user: User) -> None:
    port = _pooled_port()
    widget = await draw(user, lambda: NumberWidget(port))
    drag = only(widget, NumberDrag)
    assert drag.value == 1.5

    send(user, drag, "update:modelValue", 9.0)

    assert port.get_value() == {"e1": 1.5}
    assert drag.value == 1.5
