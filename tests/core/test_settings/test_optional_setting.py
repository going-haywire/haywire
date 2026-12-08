# tests/core/test_settings/test_optional_setting.py
"""``setting[OPTIONAL[T]]`` — a field that can hold absence.

Absence is a VALUE the user chooses ("do not pass this parameter to the wrapped
library at all"), not an opinion about whether a tier has a view. The two axes
stay orthogonal, and the settings VALUE MODEL is untouched: ``_set_keys``,
``_to_dict``/``_from_dict``, ``_reset`` and the ``__set__`` equality guard all
behave exactly as they do for any other field. These tests pin that down —
especially the property that motivated the whole design, that two routes to the
same visible state must agree.
"""

from __future__ import annotations

import pytest

from haywire.barn.builtin.types import BOOL, FLOAT, INT, OPTIONAL
from haywire.core.di.test_config import create_test_settings_registry
from haywire.core.settings import NodeSettings, Promotable, setting
from haywire.core.types.enums import PortType


class Nms(NodeSettings):
    """Mirrors the real shape: two knobs resting absent, one resting at a value."""

    eta = setting[OPTIONAL[FLOAT]](None, min=0.0, max=1.0, label="Eta", validator=lambda v: 0.0 <= v <= 1.0)
    top_k = setting[OPTIONAL[INT]](None, min=1, max=1000, label="Top K")
    min_steps = setting[OPTIONAL[INT]](-1, label="Min Steps Alive")
    flag = setting[OPTIONAL[BOOL]](None, label="Show Bounding Box")


def _bag() -> Nms:
    return Nms(registry=create_test_settings_registry())


class TestNoPathDependence:
    def test_two_routes_to_absence_agree(self):
        # The defect that motivated the design: keyed on is_locally_set, the
        # answer depended on the route taken, because a write equal to the
        # resolved value records no opinion. As a value, absence cannot do that.
        direct = _bag()
        direct.min_steps = None
        via_value = _bag()
        via_value.min_steps = 7
        via_value.min_steps = None

        assert direct.min_steps == via_value.min_steps is None
        assert direct._to_dict()["values"] == via_value._to_dict()["values"]
        assert direct._is_locally_set("min_steps") == via_value._is_locally_set("min_steps")


class TestSerialization:
    def test_a_cleared_non_absent_default_survives_a_round_trip(self):
        # The case "no local override" could never carry: on reload the field
        # must come back absent, not at its default.
        bag = _bag()
        bag.min_steps = None
        data = bag._to_dict()
        assert data["values"] == {"min_steps": None}

        restored = _bag()
        restored._from_dict(data)
        assert restored.min_steps is None

    def test_resting_absent_serializes_nothing(self):
        # Same rule as every other field: a value equal to the default is not
        # written. Nothing about absence is special-cased.
        assert _bag()._to_dict()["values"] == {}


class TestReset:
    def test_reset_returns_to_the_declared_default_not_to_absence(self):
        # Reset and "set to none" are different verbs once a default may be a
        # value — which is why the row menu offers both there.
        bag = _bag()
        bag.min_steps = None
        bag._reset("min_steps")
        assert bag.min_steps == -1


class TestValidator:
    def test_a_validator_constrains_only_the_present_domain(self):
        # Written for the wrapped type (0.0 <= v <= 1.0), it would raise
        # TypeError on None from inside a plain attribute assignment.
        bag = _bag()
        bag.eta = 0.5
        bag.eta = None
        assert bag.eta is None

    def test_a_validator_still_rejects_an_invalid_present_value(self):
        bag = _bag()
        bag.eta = 5.0
        assert bag.eta is None

    def test_the_lift_reaches_validate_itself_not_just_the_setter(self):
        # validate() has three callers, including SettingsRegistry.set_global on
        # a mirrored field — so the lift must live on the descriptor, not in a
        # guard inside __set__.
        assert Nms.eta.validate(None) is True
        assert Nms.eta.validate(0.5) is True
        assert Nms.eta.validate(5.0) is False


class TestPromotion:
    """A wrapper field is ORDINARY here — it promotes like any other.

    The pin carries the ELEMENT type, so it connects to whatever that element
    connects to; absence travels on the sink field's capability rather than on
    the declared type. There is nothing left for a fence to protect.
    """

    def test_promote_default_still_checked_against_promotable(self):
        # The ordinary rule survives; it was never wrapper-specific.
        with pytest.raises(ValueError, match="promote_default"):

            class Bad(NodeSettings):
                f = setting[OPTIONAL[INT]](
                    None, promotable=Promotable.OUTLET, promote_default=PortType.INLET
                )


class TestRestoreStamp:
    def test_a_non_absent_default_is_offered_as_the_restore_value(self):
        assert Nms.min_steps.widget_config["properties"]["restore"] == -1
