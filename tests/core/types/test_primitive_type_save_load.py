"""A primitive type that inherits ``from_dict`` loads what was saved (#385)."""

from __future__ import annotations

import json

import pytest

from haywire.barn.builtin.wires import DataWire
from haywire.core.types.base import PrimitiveType
from haywire.core.types.decorator import type as type_dec

pytestmark = pytest.mark.unit


@type_dec(wire_type=DataWire, label="Plain Float", default={"value": 0.0})
class PLAIN_FLOAT(PrimitiveType[float]):
    """A primitive with neither ``to_dict`` nor ``from_dict`` of its own."""


def test_a_saved_value_loads_back_without_an_own_from_dict():
    """#385: the inherited from_dict returned the default, so 3.5 saved loaded as 0.0."""
    field = PLAIN_FLOAT.create_field()
    field.set_value(3.5)
    restored = PLAIN_FLOAT.create_field()

    restored.from_dict(json.loads(json.dumps(field.to_dict())))

    assert restored.get_value() == 3.5


def test_a_value_absent_from_the_saved_data_loads_as_the_default():
    assert PLAIN_FLOAT.from_dict({}) == 0.0
