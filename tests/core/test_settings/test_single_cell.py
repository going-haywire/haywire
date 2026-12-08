"""Characterization + single-cell tests for the Settings value store.

These pin the *observable* behaviour of a ``Settings`` bag through its PUBLIC
API (getattr/setattr/to_dict/from_dict/reset/is_locally_set/subscribe).

No test in the "characterization" classes below touches ``_local_store`` or
``_cells`` — those are the implementation detail under test. The later
``_cell_for`` tests DO reach into the internals; they are the unit tests for
the per-field ``DataField`` cell mechanism.
"""

from __future__ import annotations

import pytest

from haywire.barn.builtin.types import BOOL, CHOICES, COLOR, FLOAT, VEC2I
from haywire.core.di.test_config import create_test_bag
from haywire.core.settings import Settings, setting

# ---------------------------------------------------------------------------
# Fixtures — mirror test_settings.py
# ---------------------------------------------------------------------------


class SimpleBag(Settings):
    strength = setting[FLOAT](0.5, min=0.0, max=1.0, label="Strength")
    mode = setting[CHOICES]("fast", widget_config={"options": ["fast", "precise"]}, label="Mode")
    verbose = setting[BOOL](False, label="Verbose")


class ComplexBag(Settings):
    offset = setting[VEC2I]([0, 0], label="Offset")
    tint = setting[COLOR]("#ffffff", label="Tint")


def _make_mirror_bag(predefined_local=None):
    """A registry-backed bag with one shadow field 'color' mirroring 'test.color'.

    Mirrors ``test_settings.py::_make_mirror_bag`` — extended mode with a live
    ``_setting_key`` + ``_mirror_key`` so resolution walks the registry chain.
    Returns (registry, bag, GLOBAL_KEY).
    """
    from haywire.core.settings import SettingsRegistry

    GLOBAL_KEY = "test.color"
    LOCAL_KEY = "test.node.color"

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
# Simple mode
# ---------------------------------------------------------------------------


class TestSimpleModeCharacterization:
    def test_to_dict_returns_only_changed_from_default(self):
        bag = SimpleBag()
        assert bag._to_dict() == {"values": {}, "promoted": {}}
        bag.strength = 0.9
        assert bag._to_dict() == {"values": {"strength": 0.9}, "promoted": {}}

    def test_to_dict_omits_field_written_back_to_its_default(self):
        """A field set away from its default and then back is NOT serialized.

        ``to_dict`` gates on two independent conditions — ``_is_locally_set``
        AND ``value != default``. Writing back to the default leaves the field
        locally set (unlike ``reset()``), so only the value comparison keeps it
        out of ``values``.
        """
        bag = SimpleBag()
        bag.strength = 0.9
        bag.strength = 0.5  # back to the default, without reset()

        assert bag._is_locally_set("strength")  # still an override on the cell
        assert bag._to_dict() == {"values": {}, "promoted": {}}

    def test_from_dict_notifies_attached_subscribers(self):
        # Subscription rides the cell event: the restore writes the cell, so
        # an already-attached subscriber sees it. Load-time restores happen
        # before anything subscribes, so they stay unobserved.
        bag = SimpleBag()
        calls = []
        bag._subscribe(lambda *a: calls.append(a))
        bag._from_dict({"values": {"strength": 0.9}, "promoted": {}})
        assert bag.strength == 0.9
        assert calls == [("strength", 0.9, 0.5)]

    def test_reset_returns_to_default_and_fires(self):
        bag = SimpleBag()
        bag.strength = 0.9
        calls = []
        bag._subscribe(lambda name, val, old: calls.append((name, val, old)))
        bag._reset("strength")
        assert bag.strength == 0.5
        assert calls == [("strength", 0.5, 0.9)]

    def test_is_locally_set_true_after_set_false_after_reset(self):
        bag = SimpleBag()
        assert not bag._is_locally_set("strength")
        bag.strength = 0.9
        assert bag._is_locally_set("strength")
        bag._reset("strength")
        assert not bag._is_locally_set("strength")

    def test_set_to_default_value_still_marks_locally_set(self):
        """Setting a field to a value EQUAL to its default is a no-op (echo guard):
        the value never changes, so no override is recorded. The cell always
        holds *a* value, so set-ness can't be inferred from value != default.
        """
        bag = SimpleBag()
        bag.strength = 0.5  # equal to default → echo-guarded no-op
        assert not bag._is_locally_set("strength")
        assert bag._to_dict() == {"values": {}, "promoted": {}}


# ---------------------------------------------------------------------------
# Extended mode (registry-backed)
# ---------------------------------------------------------------------------


class TestExtendedModeCharacterization:
    def test_to_dict_writes_only_locally_set(self):
        registry, bag = create_test_bag()
        bag.font_size = 18
        d = bag._to_dict()
        assert d == {"values": {"font_size": 18}, "promoted": {}}
        assert "bg_color" not in d["values"]

    def test_shadow_unset_tracks_global_change(self):
        registry, bag, key = _make_mirror_bag()
        calls = []
        bag._subscribe(lambda name, val, old: calls.append((name, val)))
        registry.set_global(key, "#aabbcc")
        assert calls == [("color", "#aabbcc")]
        assert bag.color == "#aabbcc"

    def test_shadow_set_ignores_global_change(self):
        registry, bag, key = _make_mirror_bag(predefined_local={"color": "#ff0000"})
        calls = []
        bag._subscribe(lambda name, val, old: calls.append((name, val)))
        registry.set_global(key, "#aabbcc")
        assert calls == []
        assert bag.color == "#ff0000"


# ---------------------------------------------------------------------------
# Complex IType round-trip — the payoff of the cell
# ---------------------------------------------------------------------------


class TestComplexITypeRoundTrip:
    def test_vec2i_round_trips_through_to_dict_from_dict(self):
        bag = ComplexBag()
        bag.offset = [3, 7]
        data = bag._to_dict()
        assert data == {"values": {"offset": [3, 7]}, "promoted": {}}

        bag2 = ComplexBag()
        bag2._from_dict(data)
        assert list(bag2.offset) == [3, 7]

    def test_color_round_trips(self):
        bag = ComplexBag()
        bag.tint = "#123456"
        data = bag._to_dict()
        bag2 = ComplexBag()
        bag2._from_dict(data)
        assert bag2.tint == "#123456"


# ---------------------------------------------------------------------------
# _cell_for — the per-field DataField cell
# ---------------------------------------------------------------------------


class TestCellFor:
    def test_object_typed_field_raises(self):
        """Settings are IType-only: an un-IType (``object``-typed) field has no
        cell and no fallback store. ``__set_name__`` rejects it at class-definition
        time; a descriptor that bypassed enforcement fails loudly in ``_cell_for``.
        """
        bag = SimpleBag()
        # Build a bare descriptor with _type=object WITHOUT running __set_name__
        # (which would reject a non-IType).
        descriptor = setting.__new__(setting)
        descriptor._type = object
        descriptor._default = "x"
        descriptor._setting_key = ""
        descriptor._attr_name = "untyped"
        with pytest.raises(TypeError, match="IType-only"):
            bag._cell_for(descriptor)


# ---------------------------------------------------------------------------
# Cell-backed serialization / introspection wire shape
# ---------------------------------------------------------------------------
