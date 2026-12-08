# tests/core/test_settings/test_settings.py
"""Tests for the Settings-based settings system.

Covers:
- Simple mode (no registry): direct local store access
- Extended mode (registry injected): resolution chain
- on_change callbacks
- mirrors= (shadow/watch behaviour)
- Serialization round-trip (to_dict / from_dict)
- Conflict detection at class-definition time
- Direct binding on node instances via @node decorator
"""

from __future__ import annotations

from typing import Any, cast

import pytest

from haywire.barn.builtin.types import BOOL, CHOICES, COLOR, FLOAT, INT, VEC2I, VEC3F, VEC4F
from haywire.core.di.test_config import create_test_bag
from haywire.core.settings import (
    NodeSettings,
    Settings,
    setting,
)

# ---------------------------------------------------------------------------
# Simple mode — no registry
# ---------------------------------------------------------------------------


class SimpleSettings(Settings):
    strength = setting[FLOAT](0.5, min=0.0, max=1.0, label="Strength")
    mode = setting[CHOICES]("fast", widget_config={"options": ["fast", "precise"]}, label="Mode")
    verbose = setting[BOOL](False, label="Verbose")


class TestSimpleMode:
    def test_reset_restores_default(self):
        bag = SimpleSettings()
        bag.strength = 0.9
        bag._reset("strength")
        assert bag.strength == 0.5

    def test_subscribe_fires_on_change(self):
        bag = SimpleSettings()
        calls = []
        bag._subscribe(lambda name, val, old: calls.append((name, val, old)))
        bag.strength = 0.8
        assert calls == [("strength", 0.8, 0.5)]


# ---------------------------------------------------------------------------
# Serialization
# ---------------------------------------------------------------------------


class TestSerialization:
    def test_round_trip(self):
        bag = SimpleSettings()
        bag.strength = 0.8
        bag.mode = "precise"
        data = bag._to_dict()

        bag2 = SimpleSettings()
        bag2._from_dict(data)
        assert bag2.strength == 0.8
        assert bag2.mode == "precise"

    def test_from_dict_unknown_keys_ignored(self):
        bag = SimpleSettings()
        bag._from_dict({"values": {"unknown_key": 42, "strength": 0.7}, "promoted": {}})
        assert bag.strength == 0.7


# ---------------------------------------------------------------------------
# Change notification — subscribe() rides the cell event
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Extended mode — resolution chain with registry
# ---------------------------------------------------------------------------


class TestExtendedMode:
    def test_reset_falls_back_to_default(self):
        registry, bag = create_test_bag(predefined_local={"bg_color": "#ff0000"})
        bag._reset("bg_color")
        assert bag.bg_color == "#ffffff"


# ---------------------------------------------------------------------------
# mirror callback suppression (shadow / watch global-change filtering)
# ---------------------------------------------------------------------------


def _make_mirror_bag(predefined_local=None):
    """Build a Settings bag with one shadow field ('color') mirroring the global
    key 'test.color'.  Returns (registry, bag, GLOBAL_KEY).

    _setting_key must be set so the descriptor enters extended-mode resolution;
    _mirror_key points it at the global registry entry.
    """
    from haywire.core.settings import SettingsRegistry

    GLOBAL_KEY = "test.color"
    LOCAL_KEY = "test.node.color"  # simulates a node-scoped field key

    class MirrorBag(Settings):
        color = setting[COLOR]("#ffffff", label="Color")

    MirrorBag.color._setting_key = LOCAL_KEY
    MirrorBag.color._mirror_key = GLOBAL_KEY

    registry = SettingsRegistry()
    registry.define(GLOBAL_KEY, "#ffffff", type_=COLOR)

    bag = MirrorBag(registry=registry)
    bag._subscribe_settings()

    if predefined_local:
        for name, value in predefined_local.items():
            setattr(bag, name, value)

    return registry, bag, GLOBAL_KEY


# ---------------------------------------------------------------------------
# @node decorator + direct binding on node instances
# ---------------------------------------------------------------------------


class TestNodeDirectBinding:
    @pytest.fixture(autouse=True)
    def _ambient_di(self, test_injector):
        """Force-resolve ambient singletons through the hardened fixture.

        Goes through ``test_injector`` (not a bare ``create_test_injector()``)
        so the ambient DI globals it repoints are snapshot/restored on
        teardown instead of leaking into later tests.
        """
        from haywire.core.settings import SettingsRegistry
        from haywire.core.types.registry import TypeRegistry

        test_injector.get(TypeRegistry)
        test_injector.get(SettingsRegistry)

    def test_conflict_raises_at_decoration(self):
        from haywire.core.node import BaseNode, node

        with pytest.raises(ValueError, match="_ConflictNode"):

            @node(label="Conflict Node")
            class _ConflictNode(BaseNode):
                class init(NodeSettings):  # 'init' is a BaseNode method
                    x = setting[FLOAT](1.0)

    def test_serialization_round_trip_on_node(self):
        from haywire.core.node import BaseNode, node

        @node(label="Test Serial Node")
        class _TestSerialNode(BaseNode):
            class filter(NodeSettings):
                strength = setting[FLOAT](0.5)

        wrapper = type("W", (), {"node_id": "w1", "notify": lambda *a: None})()
        n = cast(Any, _TestSerialNode)("n1", wrapper)
        n.filter.strength = 0.9

        data = n._to_dict()
        assert data["settings"]["filter"]["values"]["strength"] == 0.9

        n2 = cast(Any, _TestSerialNode)("n2", wrapper)
        n2._initialize_from_dict({"settings": data["settings"]})
        assert n2.filter.strength == 0.9


# ---------------------------------------------------------------------------
# New params: type_, stored, validator
# ---------------------------------------------------------------------------


class StoredSettings(Settings):
    stored_field = setting[FLOAT](0.5)


class ValidatedSettings(Settings):
    positive = setting[FLOAT](1.0, validator=lambda v: v > 0)


class TestStoredSetting:
    def test_stored_field_appears_in_to_dict(self):
        bag = StoredSettings()
        bag.stored_field = 0.9
        d = bag._to_dict()
        assert "stored_field" in d["values"]


class TestValidatorSetting:
    def test_validate_returns_false_for_invalid_value(self):
        descriptor = ValidatedSettings.__dict__["positive"]
        assert descriptor.validate(0) is False
        assert descriptor.validate(-1.0) is False

    def test_set_silently_rejects_invalid_value(self):
        bag = ValidatedSettings()
        bag.positive = 5.0
        bag.positive = -1.0  # invalid — silently rejected
        assert bag.positive == 5.0

    def test_rejected_value_does_not_fire_on_change(self):
        bag = ValidatedSettings()
        bag.positive = 5.0
        calls = []
        bag._subscribe(lambda name, val, old: calls.append((name, val, old)))
        bag.positive = -1.0  # invalid — no callback
        assert calls == []

    def test_invalid_default_raises_at_definition_time(self):
        with pytest.raises(ValueError, match=r"\b3\b"):

            class BadSettings(Settings):
                bad = setting[INT](3, validator=lambda v: v % 2 == 0)


# ---------------------------------------------------------------------------
# Vec types — type inference, validation, serialization
# ---------------------------------------------------------------------------


class VecSettings(Settings):
    pos = setting[VEC3F]([0.0, 0.0, 0.0])
    coord = setting[VEC2I]([0, 0])
    color = setting[VEC4F]([1.0, 0.0, 0.0, 1.0])


class TestVecTypes:
    def test_serialization_round_trip(self):
        bag = VecSettings()
        bag.pos = [1.0, 2.0, 3.0]
        data = bag._to_dict()
        assert data["values"]["pos"] == [1.0, 2.0, 3.0]

        bag2 = VecSettings()
        bag2._from_dict(data)
        assert bag2.pos == [1.0, 2.0, 3.0]
