"""VectorWidget follows its port's vector, one drag a component, and keeps them on no value.

The second test is a characterization: ``on_model_changed`` returns on a falsy value, so a port
emptied from elsewhere (an edge delivering none) leaves the drags at the last vector they showed.
No page says what a vector widget shows for no vector.
"""

from __future__ import annotations

import pytest
from nicegui.testing import User

from haywire.barn.builtin.types import VEC3F
from haywire.barn.builtin.widgets.vector_widget import VectorWidget
from haywire.core.types.enums import PortType
from haywire.core.types.port import DataPort
from haywire.ui.components.number.drag import NumberDrag
from tests.ui.widget.on_page import draw, inside

pytestmark = [pytest.mark.unit, pytest.mark.anyio]


def _port() -> DataPort:
    port = DataPort(
        registry_id="n",
        registry_key=VEC3F.class_identity.registry_key,
        label="V",
        id="v",
        type_cls=VEC3F,
        port_type=PortType.INLET,
    )
    port.set_value([1.0, 2.0, 3.0])
    return port


async def test_a_vector_from_elsewhere_moves_the_drags(user: User) -> None:
    port = _port()
    widget = await draw(user, lambda: VectorWidget(port))

    port.set_value([4.0, 5.0, 6.0])

    assert [drag.value for drag in inside(widget, NumberDrag)] == [4.0, 5.0, 6.0]


async def test_no_value_from_elsewhere_leaves_the_drags_as_they_are(user: User) -> None:
    port = _port()
    widget = await draw(user, lambda: VectorWidget(port))

    port.set_value(None)

    assert [drag.value for drag in inside(widget, NumberDrag)] == [1.0, 2.0, 3.0]
