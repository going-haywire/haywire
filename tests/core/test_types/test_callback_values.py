"""Callback values: present values save and travel as their type (absence: `test_callback_absence.py`)."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.integration


class TestCallbackFields:
    def test_a_callback_value_saves_and_loads(self, library_system):
        from haywire.barn.builtin.types import CALLBACK

        field = CALLBACK.create_field()
        field.set_value("tick")
        restored = CALLBACK.create_field()

        restored.from_dict(field.to_dict())

        assert restored.get_value() == "tick"


class TestOptionalKeepsAbsence:
    def test_an_optional_field_saves_absence_as_null(self, library_system):
        from haywire.barn.builtin.types import INT, OPTIONAL

        field = OPTIONAL[INT].create_field()
        field.set_value(None)

        assert field.to_dict() is None


class TestPooledDataFields:
    def test_a_pooled_data_field_keeps_every_value(self, library_system):
        from haybale_core.types import POOLED
        from haywire.barn.builtin.types import FLOAT

        pool = POOLED[FLOAT].create_field()

        pool.set_value(0.0, source_id="e1")
        pool.set_value(1.0, source_id="e2")
        pool.set_value(None, source_id="e2")

        assert not pool.accepts_absence()
        assert pool.get_value() == {"e1": 0.0, "e2": None}
