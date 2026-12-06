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
    def test_its_field_coerces_what_is_written(self, library_system):
        field = _type(library_system, "TEST_INT").create_field()

        field.set_value(2.0)

        assert field.get_value() == 2
        assert isinstance(field.get_value(), int)

    def test_a_value_survives_save_and_load(self, library_system):
        assert _round_trip(_type(library_system, "TEST_INT"), 7) == 7


class TestDerivedType:
    def test_it_starts_at_its_own_default(self, library_system):
        assert _type(library_system, "TEST_TEMPERATURE").create_field().get_value() == 20.0

    def test_it_saves_and_loads_as_its_parent_does(self, library_system):
        assert _round_trip(_type(library_system, "TEST_TEMPERATURE"), 36.6) == 36.6

    def test_it_travels_on_its_parents_wire(self, library_system):
        temperature = _type(library_system, "TEST_TEMPERATURE")
        parent = _type(library_system, "TEST_FLOAT")

        assert issubclass(temperature, parent)
        assert temperature.class_identity.wire_type is parent.class_identity.wire_type


class TestStructuredType:
    def test_it_starts_at_its_default(self, library_system):
        point = _type(library_system, "TEST_POINT")

        assert point.create_field().get_value() == point(x=0.0, y=0.0)

    def test_an_instance_survives_save_and_load(self, library_system):
        point = _type(library_system, "TEST_POINT")

        assert _round_trip(point, point(x=1.5, y=-2.0)) == point(x=1.5, y=-2.0)

    def test_a_worker_reads_the_instance(self, library_system):
        point = _type(library_system, "TEST_POINT")
        field = point.create_field()

        field.set_value(point(x=3.0, y=4.0))

        assert field.get_value().x == 3.0
