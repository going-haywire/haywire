"""A primitive type must declare a default value it can hold."""

from __future__ import annotations

import pytest

from haywire.barn.builtin.wires import DataWire
from haywire.core.types.base import PrimitiveType
from haywire.core.types.decorator import type as type_dec

pytestmark = pytest.mark.unit


def test_a_primitive_type_without_a_default_value_is_rejected():
    with pytest.raises(TypeError, match="value"):

        @type_dec(wire_type=DataWire, label="NoValue", default={})
        class NoValue(PrimitiveType[str]):
            pass


def test_a_primitive_type_with_a_none_default_is_rejected():
    with pytest.raises(TypeError, match="OPTIONAL"):

        @type_dec(wire_type=DataWire, label="NoneValue", default={"value": None})
        class NoneValue(PrimitiveType[str]):
            pass
