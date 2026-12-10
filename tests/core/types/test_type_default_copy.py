"""A list or dict in ``@type(default=…)`` is never shared between the values built from it (#386)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import pytest

from haywire.barn.builtin.wires import DataWire
from haywire.core.types.base import BaseType, PrimitiveType
from haywire.core.types.decorator import type as type_dec

pytestmark = pytest.mark.unit

ITEMS_DEFAULT: dict[str, Any] = {"items": []}
VALUE_DEFAULT: dict[str, Any] = {"value": []}


@type_dec(wire_type=DataWire, label="Item Record", default=ITEMS_DEFAULT)
@dataclass
class ITEM_RECORD(BaseType):
    """A structured type whose one field is a list."""

    items: list[int] = field(default_factory=list)


@type_dec(wire_type=DataWire, label="Item Bag", default={"items": []})
class ITEM_BAG(BaseType):
    """A structured type that is not a dataclass."""

    def __init__(self, items: list[int]):
        self.items = items


@type_dec(wire_type=DataWire, label="Item List", default=VALUE_DEFAULT)
class ITEM_LIST(PrimitiveType[list]):
    """A primitive whose value is a list."""


def _read(f: Any) -> Any:
    return f.get_value()


def _reset_and_read(f: Any) -> Any:
    f.reset()
    return f.get_value()


_record_field = ITEM_RECORD.create_field()
_list_field = ITEM_LIST.create_field()

# Each case hands out a list that started as the declared default, by one path.
HAND_OUTS: dict[str, Callable[[], Any]] = {
    "structured-field": lambda: _read(ITEM_RECORD.create_field()).items,
    "structured-field-reset": lambda: _reset_and_read(_record_field).items,
    "primitive-field": lambda: _read(ITEM_LIST.create_field()),
    "primitive-field-reset": lambda: _reset_and_read(_list_field),
    "primitive-from-dict-unsaved": lambda: ITEM_LIST.from_dict({}),
    "primitive-without-value": lambda: ITEM_LIST().value,
    "create-default": lambda: ITEM_RECORD.create_default().items,
    "non-dataclass-to-dict": lambda: ITEM_BAG.create_default().to_dict()["items"],
    "non-dataclass-from-dict": lambda: ITEM_BAG.from_dict({"items": [5]}).items,
}


@pytest.mark.parametrize("hand_out", HAND_OUTS.values(), ids=HAND_OUTS.keys())
def test_a_default_list_changed_in_place_leaves_the_next_one_as_declared(hand_out):
    """#386: every field shared the one default list, so one node's append reached them all."""
    hand_out().append(1)

    assert hand_out() == []
    assert ITEMS_DEFAULT == {"items": []}
    assert VALUE_DEFAULT == {"value": []}
