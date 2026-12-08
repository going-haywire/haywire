"""LayoutDirection side/vector tables and the invariants that keep them honest."""

from __future__ import annotations

import pytest

from haywire.core.types import LayoutDirection

L2R = LayoutDirection.LEFT_TO_RIGHT
R2L = LayoutDirection.RIGHT_TO_LEFT
T2B = LayoutDirection.TOP_TO_BOTTOM
B2T = LayoutDirection.BOTTOM_TO_TOP


class _FakePort:
    """Minimal stand-in — side_for/vector_for call is_inlet() and is_swinglet()."""

    def __init__(self, is_inlet: bool, swinglet: bool = False) -> None:
        self._is_inlet = is_inlet
        self._swinglet = swinglet

    def is_swinglet(self) -> bool:
        return self._swinglet

    def is_inlet(self) -> bool:
        return self._is_inlet


@pytest.mark.unit
class TestLayoutDirectionInvariants:
    @pytest.mark.parametrize("direction", list(LayoutDirection))
    def test_side_and_vector_agree_on_axis(self, direction):
        """The one contract worth enforcing: a mismatch fails silently in the DOM."""
        horizontal_sides = {"left", "right"}
        for side, (vx, vy) in (
            (direction.inlet_side, direction.inlet_vector),
            (direction.outlet_side, direction.outlet_vector),
        ):
            side_is_horizontal = side in horizontal_sides
            vector_is_horizontal = vx != 0
            assert side_is_horizontal == vector_is_horizontal
            # left/top are the negative directions on their axis.
            assert (side in ("left", "top")) == ((vx + vy) < 0)


@pytest.mark.unit
class TestLayoutDirectionCoerce:
    @pytest.mark.parametrize("bad", ["", "sideways", "L2R", None, 3, object()])
    def test_unknown_values_degrade_to_l2r_rather_than_raise(self, bad):
        """This runs on the render path — a stale string must not kill a card."""
        assert LayoutDirection.coerce(bad) is L2R
