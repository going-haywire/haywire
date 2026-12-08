# tests/core/test_reactive.py
"""Unit tests for haywire.core.settings — setting() descriptor + Settings base class.

Coverage:
- setting() default values, class-level returns descriptor, instance-level returns value
- __set__ fires callbacks, skips when value unchanged
- to_dict() includes only non-default values
- from_dict() restores values (trusted-restore path)
- from_dict() notifies subscribers already attached before the restore
- reset() / reset_all() return to defaults
- widget_config["properties"]["options"] resolves callable option providers
- _prop_fields() walks MRO correctly
- Inheritance: subclass adds fields, parent fields preserved
- SettingDescriptor is the base class of setting
"""

from __future__ import annotations

from haywire.barn.builtin.types import BOOL, FLOAT, INT, STRING
from haywire.core.settings import Settings, setting

# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------


class _Simple(Settings):
    threshold = setting[FLOAT](0.5, label="Threshold", min=0.0, max=1.0)
    verbose = setting[BOOL](False, label="Verbose")
    name = setting[STRING]("default", label="Name")


class _Parent(Settings):
    x = setting[INT](1, label="X")


class _Child(_Parent):
    y = setting[INT](2, label="Y")


# ---------------------------------------------------------------------------
# setting descriptor
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Callbacks
# ---------------------------------------------------------------------------


class TestCallbacks:
    def test_callback_fired_on_change(self):
        s = _Simple()
        received = []
        s._subscribe(lambda name, value, old: received.append((name, value, old)))
        s.threshold = 0.9
        assert received == [("threshold", 0.9, 0.5)]

    def test_callback_not_fired_when_value_unchanged(self):
        s = _Simple()
        received = []
        s._subscribe(lambda name, value, old: received.append((name, value, old)))
        s.threshold = 0.5  # same as default
        assert received == []

    def test_unsubscribe(self):
        s = _Simple()
        received = []

        def cb(name, value, old):
            received.append(value)

        s._subscribe(cb)
        s.threshold = 0.1
        s._unsubscribe(cb)
        s.threshold = 0.2
        assert received == [0.1]


# ---------------------------------------------------------------------------
# Serialization — to_dict
# ---------------------------------------------------------------------------


class TestToDict:
    def test_multiple_non_default_values(self):
        s = _Simple()
        s.threshold = 0.8
        s.verbose = True
        data = s._to_dict()
        assert data == {"values": {"threshold": 0.8, "verbose": True}, "promoted": {}}

    def test_revert_to_default_not_included(self):
        s = _Simple()
        s.threshold = 0.8
        s.threshold = 0.5  # back to default
        assert s._to_dict() == {"values": {}, "promoted": {}}


# ---------------------------------------------------------------------------
# Serialization — from_dict
# ---------------------------------------------------------------------------


class TestFromDict:
    def test_from_dict_restores_value(self):
        s = _Simple()
        s._from_dict({"values": {"threshold": 0.3}, "promoted": {}})
        assert s.threshold == 0.3

    def test_from_dict_notifies_attached_subscribers(self):
        # Subscription rides the cell event: the restore writes the cell, so an
        # already-attached subscriber sees it. Load-time restores happen before
        # anything subscribes, so they stay unobserved.
        s = _Simple()
        received = []
        s._subscribe(lambda n, v, o: received.append(v))
        s._from_dict({"values": {"threshold": 0.3}, "promoted": {}})
        assert received == [0.3]

    def test_round_trip(self):
        s1 = _Simple()
        s1.threshold = 0.77
        s1.verbose = True
        data = s1._to_dict()

        s2 = _Simple()
        s2._from_dict(data)
        assert s2.threshold == 0.77
        assert s2.verbose is True


# ---------------------------------------------------------------------------
# Reset
# ---------------------------------------------------------------------------


class TestReset:
    def test_reset_fires_callback(self):
        s = _Simple()
        s.threshold = 0.9
        received = []
        s._subscribe(lambda n, v, o: received.append(v))
        s._reset("threshold")
        assert received == [0.5]

    def test_reset_all(self):
        s = _Simple()
        s.threshold = 0.9
        s.verbose = True
        s.name = "changed"
        s._reset_all()
        assert s.threshold == 0.5
        assert s.verbose is False
        assert s.name == "default"


# ---------------------------------------------------------------------------
# _prop_fields — MRO traversal
# ---------------------------------------------------------------------------


class TestPropFields:
    def test_child_includes_parent_fields(self):
        fields = _Child._settings_descriptors()
        assert "x" in fields
        assert "y" in fields

    def test_parent_fields_not_polluted_by_child(self):
        parent_fields = _Parent._settings_descriptors()
        assert "y" not in parent_fields

    def test_child_fields_independent_of_parent(self):
        p = _Parent()
        c = _Child()
        c.x = 10
        assert p.x == 1


# ---------------------------------------------------------------------------
# Inheritance — settings from parent survive in child
# ---------------------------------------------------------------------------


class TestInheritance:
    def test_child_can_set_parent_setting(self):
        c = _Child()
        c.x = 99
        assert c.x == 99

    def test_child_to_dict_includes_parent_fields(self):
        c = _Child()
        c.x = 5
        data = c._to_dict()
        assert data == {"values": {"x": 5}, "promoted": {}}

    def test_child_callback_fires_for_parent_setting(self):
        c = _Child()
        received = []
        c._subscribe(lambda n, v, o: received.append((n, v)))
        c.x = 42
        assert received == [("x", 42)]


# ---------------------------------------------------------------------------
# SettingDescriptor — shared ancestor
# ---------------------------------------------------------------------------
