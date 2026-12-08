"""DataField.on_changed fires a FieldChange payload (value, old, field_id).

The cell is the one change primitive, so its event must carry the old value
and the field's identity — the (name, value, old) contract bag.subscribe
promises rides on this payload.
"""

from __future__ import annotations

from haywire.barn.builtin.types import FLOAT
from haywire.core.types.fields import FieldChange


def _make_field(seed: float):
    return FLOAT.create_field(default_override={"value": seed})


def test_on_changed_delivers_field_change_with_old_value():
    cell = _make_field(1.0)
    seen: list[FieldChange] = []
    cell.on_changed.append(seen.append)

    cell.set_value(2.0)

    assert len(seen) == 1
    change = seen[0]
    assert isinstance(change, FieldChange)
    assert change.value == 2.0
    assert change.old == 1.0


def test_reset_and_from_dict_stay_silent():
    """Silent-restore semantics are unchanged: reset()/from_dict() never fire."""
    cell = _make_field(1.0)
    seen: list[FieldChange] = []
    cell.on_changed.append(seen.append)

    cell.reset()
    cell.from_dict(FLOAT(value=9.0).to_dict())

    assert seen == []
