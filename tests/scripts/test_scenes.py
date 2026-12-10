"""Tests for scripts/scenes.py: where a scene's numbered callout lands in its target."""

from __future__ import annotations

import pytest

from scripts.scenes import CALLOUT_MARGIN, CALLOUT_RADIUS, callout_centre

pytestmark = pytest.mark.unit

INSET = CALLOUT_RADIUS + CALLOUT_MARGIN
BOX = (100.0, 50.0, 400.0, 300.0)


def test_a_callout_goes_where_its_fractions_point_inside_the_box() -> None:
    assert callout_centre(BOX, (0.5, 0.25)) == (300.0, 125.0)


@pytest.mark.parametrize(
    ("at", "expected"),
    [
        ((0.0, 0.0), (100.0 + INSET, 50.0 + INSET)),
        ((1.0, 1.0), (500.0 - INSET, 350.0 - INSET)),
        # On the boundary: a point exactly one inset from the edge stays where it is.
        ((INSET / 400.0, INSET / 300.0), (100.0 + INSET, 50.0 + INSET)),
    ],
)
def test_a_callout_near_an_edge_is_moved_inward_until_it_lies_wholly_in_the_box(
    at: tuple[float, float], expected: tuple[float, float]
) -> None:
    assert callout_centre(BOX, at) == pytest.approx(expected)


@pytest.mark.parametrize(
    ("width", "expected_x"),
    [
        (2 * INSET - 1, 10.0 + (2 * INSET - 1) / 2),  # too narrow: the middle
        (2 * INSET, 10.0 + INSET),  # exactly wide enough: the one place it fits
    ],
)
def test_along_an_axis_too_short_for_the_mark_the_callout_sits_in_the_middle(
    width: float, expected_x: float
) -> None:
    x, _ = callout_centre((10.0, 0.0, width, 300.0), (0.0, 0.5))
    assert x == pytest.approx(expected_x)
