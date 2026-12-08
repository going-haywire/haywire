"""The datatype canon's examples in haybale-testing: a new primitive, a derived type, a structured type."""

from __future__ import annotations

import json

import pytest

pytestmark = pytest.mark.integration


def _type(library_system, registry_id: str):
    """Return the registered haybale-testing datatype ``registry_id``."""
    type_cls = library_system.get_type_registry().get_type_class(f"haybale-testing:type:{registry_id}")
    assert type_cls is not None, registry_id
    return type_cls


def _round_trip(type_cls, value):
    """Save a field of *type_cls* holding *value* through JSON and load it into a fresh field."""
    field = type_cls.create_field()
    field.set_value(value)
    restored = type_cls.create_field()
    restored.from_dict(json.loads(json.dumps(field.to_dict())))
    return restored.get_value()


class TestNewPrimitive:
    def test_a_value_survives_save_and_load(self, library_system):
        assert _round_trip(_type(library_system, "TEST_INT"), 7) == 7


class TestStructuredType:
    def test_an_instance_survives_save_and_load(self, library_system):
        point = _type(library_system, "TEST_POINT")

        assert _round_trip(point, point(x=1.5, y=-2.0)) == point(x=1.5, y=-2.0)
