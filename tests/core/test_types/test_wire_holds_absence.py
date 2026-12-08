"""A wire type that holds absence gives the types declared on it fields that can hold `None` (Q14, Q22)."""

from __future__ import annotations

from dataclasses import dataclass

import pytest

pytestmark = pytest.mark.integration


def _record_type(default):
    """A dataclass type on `CallbackWire` with the given declared default."""
    from haywire.barn.builtin.wires import CallbackWire
    from haywire.core.types import BaseType
    from haywire.core.types import type as type_dec

    @type_dec(wire_type=CallbackWire, label="Probe Record", default=default)
    @dataclass
    class PROBE_RECORD(BaseType):
        name: str = ""

    return PROBE_RECORD


class TestAPrimitiveOnTheWire:
    def test_a_linked_value_can_be_absent(self, library_system):
        from haywire.barn.builtin.types import CALLBACK

        field = CALLBACK.create_field()
        field.set_value(None, source_id="e1")

        assert field.has_linked_value()
        assert field.get_value() is None


class TestADataclassOnTheWire:
    def test_a_none_default_starts_and_resets_absent(self, library_system):
        field = _record_type(None).create_field()
        assert field.get_value() is None

        field.reset()

        assert field.get_value() is None
        assert field.accepts_absence()

    def test_it_takes_absence_after_a_value(self, library_system):
        record = _record_type(None)
        field = record.create_field()
        field.set_value(record(name="n"))

        field.set_value(None)

        assert field.get_value() is None
