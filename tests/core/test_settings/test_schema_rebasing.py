# tests/core/test_settings/test_schema_rebasing.py
"""Tests for FrameworkSettings and LibrarySettings rebased on Settings.

Verifies:
- FrameworkSettings/LibrarySettings extend Settings (setting descriptor works)
- _prop_fields() returns expected descriptors
- namespace= kwarg sets _setting_key on all settings
- Deep inheritance (subclassing a GS/LS subclass) raises TypeError
- Class-level access returns the setting descriptor (for mirrors=)
- Registry reads _prop_fields() correctly
"""

from __future__ import annotations

import pytest

from haywire.barn.builtin.types import FLOAT, INT, STRING
from haywire.core.settings import FrameworkSettings, LibrarySettings, setting
from haywire.core.settings.decorator import settings
from haywire.core.settings.registry import SettingsRegistry

# ---------------------------------------------------------------------------
# FrameworkSettings extends Settings
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# LibrarySettings extends Settings
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Deep inheritance blocking
# ---------------------------------------------------------------------------


class TestDeepInheritanceBlocked:
    def test_globalSettings_direct_subclass_allowed(self):
        """Directly subclassing FrameworkSettings must succeed and configure namespace."""

        class DirectGS(FrameworkSettings, namespace="direct.gs"):
            x = setting[INT](0)

        assert DirectGS._namespace == "direct.gs"

    def test_globalSettings_deep_subclass_raises(self):
        """Subclassing a FrameworkSettings subclass must raise TypeError."""

        class DirectGS(FrameworkSettings, namespace="deep.gs"):
            x = setting[INT](0)

        with pytest.raises(TypeError, match="FrameworkSettings"):

            class DeepGS(DirectGS):
                y = setting[INT](1)

    def test_librarySettings_deep_subclass_raises(self):
        """Subclassing a LibrarySettings subclass must raise TypeError."""

        class DirectLS(LibrarySettings):
            x = setting[INT](0)

        with pytest.raises(TypeError, match="LibrarySettings"):

            class DeepLS(DirectLS):
                y = setting[INT](1)


# ---------------------------------------------------------------------------
# Registry integration: _prop_fields()
# ---------------------------------------------------------------------------


class TestRegistryReadsPropFields:
    def test_register_schema_reads_prop_fields(self):
        """register_schema() correctly reads _prop_fields() from FrameworkSettings class."""

        class RegGS(FrameworkSettings, namespace="reg.gs"):
            value = setting[INT](99)

        registry = SettingsRegistry()
        registry.register_schema(RegGS)

        val, _ = registry.resolve("reg.gs.value")
        assert val == 99

    def test_auto_define_with_choices_speaks_choices_type(self):
        """A settings-file entry with 'choices' auto-defines as setting[CHOICES] —
        widget_key is MENU_WIDGET and options land in widget_config.
        """
        import json
        import os
        import tempfile

        from haywire.barn.builtin import widget_keys

        registry = SettingsRegistry()
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            f.write(json.dumps({"custom": {"pick": {"value": "a", "choices": ["a", "b"], "type": "str"}}}))
            path = f.name

        try:
            registry.load_from_json(path, tier="workspace")
            defn = registry.get_definition("custom.pick")
            assert defn is not None
            assert defn.widget_key == widget_keys.MENU_WIDGET
            assert defn.widget_config["properties"]["options"] == ["a", "b"]
        finally:
            os.unlink(path)

    def test_settings_decorator_sets_setting_keys(self):
        """@settings decorator sets _setting_key on all settings via _prop_fields()."""

        @settings(namespace="dec.ls")
        class DecLS(LibrarySettings):
            speed = setting[FLOAT](1.0)
            mode = setting[STRING]("fast")

        fields = DecLS._settings_descriptors()
        assert fields["speed"]._setting_key == "dec.ls.speed"
        assert fields["mode"]._setting_key == "dec.ls.mode"
