"""What @type refuses: a type needs a wire type; a widget is the author's call."""

from __future__ import annotations

import pytest

from haywire.core.types.base import PrimitiveType
from haywire.core.types.decorator import type as type_dec

pytestmark = pytest.mark.unit


def test_a_value_type_without_a_wire_type_is_refused():
    with pytest.raises(TypeError):

        @type_dec(label="NoWire", default={"value": ""})
        class NoWire(PrimitiveType[str]):
            pass


@pytest.mark.parametrize(
    ("element", "wire_name"),
    [("INT", "DataWire"), ("EXEC", "ControlWire"), ("CALLBACK", "CallbackWire")],
)
def test_optional_travels_on_its_elements_wire_type(element, wire_name):
    from haywire.barn.builtin import types, wires
    from haywire.core.types.wire import wire_type_of

    wire = wire_type_of(types.OPTIONAL[getattr(types, element)])  # type: ignore[misc]

    assert wire is not None
    assert wire.id == getattr(wires, wire_name).id
