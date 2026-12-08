"""Carrier values and the CARRIER and BUNDLE types."""

from __future__ import annotations

import pytest

from haywire.barn.builtin.carrier import BundleValue, Stamp
from haywire.barn.builtin.types import FLOAT, INT

pytestmark = pytest.mark.unit


def test_stamping_returns_a_new_carrier_and_leaves_the_original_alone():
    base = BundleValue()
    one = base.stamped("t", 1.5, FLOAT)
    other = base.stamped("x", 2, INT)
    assert dict(base.fields) == {}
    assert one.fields["t"] == Stamp(1.5, FLOAT.class_identity.registry_key)
    assert "x" not in one.fields
    assert "t" not in other.fields
