"""A setting's ``min`` and ``max`` hold on every write, not only in its widget (#638).

A write outside the range is refused as a write the field's ``validator`` rejects is:
a node's bag drops it, the registry raises ``ValueError``. Both bounds are inclusive.
"""

from __future__ import annotations

import math

import pytest
from injector import Injector

from haybale_graph_editor.settings.node_skin_settings import NodeSkinSettings
from haywire.barn.builtin.types import FLOAT, INT, OPTIONAL
from haywire.core.settings import NodeSettings, setting
from haywire.core.settings.registry import SettingsRegistry


class _Ranged(NodeSettings):
    level = setting[INT](5, min=0, max=10)
    ratio = setting[FLOAT](0.5, min=0.0, max=1.0)
    limit = setting[OPTIONAL[INT]](None, min=1, max=100)


# The bounds and the issue's example come from the declaration in haybale-graph-editor.
_FOLD_INDENT_DEFAULT, _FOLD_INDENT_MIN, _FOLD_INDENT_MAX = 12, 0, 40

_BOUNDARY_CASES = [
    pytest.param(-1, False, id="below-min"),
    pytest.param(0, True, id="at-min"),
    pytest.param(10, True, id="at-max"),
    pytest.param(11, False, id="above-max"),
]


@pytest.mark.parametrize(("value", "lands"), _BOUNDARY_CASES)
def test_a_node_setting_write_lands_only_within_its_range(value: int, lands: bool):
    bag = _Ranged()
    bag.level = value
    assert bag.level == (value if lands else 5)


def test_nan_is_outside_a_range():
    """NaN compares false with both bounds; a range that let it through would admit a non-number."""
    bag = _Ranged()
    bag.ratio = math.nan
    assert bag.ratio == 0.5


def test_an_optional_field_can_still_be_cleared_past_its_range():
    """Absence (``None``) is not a number, so a range never refuses clearing an ``OPTIONAL`` field."""
    bag = _Ranged()
    bag.limit = 50
    bag.limit = None
    assert bag.limit is None


def test_an_optional_field_refuses_a_present_value_outside_its_range():
    bag = _Ranged()
    bag.limit = 0
    assert bag.limit is None


@pytest.fixture
def skin_registry(test_injector: Injector) -> SettingsRegistry:
    """A test injector's registry with ``NodeSkinSettings``; ``test_injector`` restores the class after."""
    registry = test_injector.get(SettingsRegistry)
    registry.register_schema(NodeSkinSettings)
    return registry


@pytest.mark.parametrize(
    ("value", "lands"),
    [
        pytest.param(_FOLD_INDENT_MIN - 1, False, id="below-min"),
        pytest.param(_FOLD_INDENT_MIN, True, id="at-min"),
        pytest.param(_FOLD_INDENT_MAX, True, id="at-max"),
        pytest.param(_FOLD_INDENT_MAX + 1, False, id="above-max"),
    ],
)
def test_a_library_setting_write_lands_only_within_its_range(skin_registry, value: int, lands: bool):
    """The issue's example: ``fold_indent`` declares ``min=0, max=40`` and took ``-1`` on master."""
    NodeSkinSettings().fold_indent = value
    assert NodeSkinSettings().fold_indent == (value if lands else _FOLD_INDENT_DEFAULT)


@pytest.mark.parametrize("value", [_FOLD_INDENT_MIN - 1, _FOLD_INDENT_MAX + 1])
def test_the_registry_refuses_a_library_setting_outside_its_range(skin_registry, value: int):
    """``set_global`` raises for it, as for a value the validator rejects; the panel shows that error."""
    key = NodeSkinSettings.fold_indent.storage_key
    with pytest.raises(ValueError, match=key):
        skin_registry.set_global(key, value)
    assert skin_registry.get_global(key).is_set is False
