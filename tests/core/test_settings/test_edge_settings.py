"""A style bag is a settings flavour of its own, named by a wire type."""

from __future__ import annotations

import pytest

from haywire.barn.builtin.types import FLOAT
from haywire.core.settings import EdgeSettings, setting

pytestmark = pytest.mark.unit


class _Style(EdgeSettings):
    width = setting[FLOAT](3.0, label="Width")


def test_an_edge_bag_round_trips_its_set_values():
    bag = _Style()
    bag.width = 5.0
    restored = _Style()
    restored._from_dict({"values": bag._to_dict()["values"]})
    assert restored.width == 5.0
    assert restored._is_locally_set("width")


def test_an_unknown_key_is_skipped():
    bag = _Style()
    bag._from_dict({"values": {"colour": "#ff0000", "width": 4.0}})
    assert bag._to_dict()["values"] == {"width": 4.0}
