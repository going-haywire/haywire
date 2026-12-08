# tests/core/test_settings/test_hot_reload.py
"""Tests for SettingsRegistry hot-reload: register_schema / unregister."""

from __future__ import annotations

from haywire.barn.builtin.types import INT, STRING
from haywire.core.settings import setting
from haywire.core.settings.registry import SettingsRegistry
from haywire.core.settings.settings_framework import FrameworkSettings

# ---------------------------------------------------------------------------
# register_schema for FrameworkSettings
# ---------------------------------------------------------------------------


class _HotGS(FrameworkSettings, namespace="hot.gs"):
    alpha = setting[INT](7, label="Alpha")
    beta = setting[STRING]("abc", label="Beta")


# ---------------------------------------------------------------------------
# register_schema for LibrarySettings
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Unregister / hot-reload cycle
# ---------------------------------------------------------------------------


class TestHotReloadCycle:
    def test_fields_gone_after_unregister(self):
        registry = SettingsRegistry()
        registry.register_schema(_HotGS)
        registry.set_global("hot.gs.alpha", 42)

        # Simulate unregister (library removal)
        registry_key = _HotGS.class_identity.registry_key
        registry._unregister_class(registry_key)

        # Definition should be gone; registry.resolve raises KeyError
        assert not registry.has_definition("hot.gs.alpha")

    def test_re_register_restores_defaults(self):
        registry = SettingsRegistry()
        registry.register_schema(_HotGS)
        registry.set_global("hot.gs.alpha", 42)

        registry_key = _HotGS.class_identity.registry_key
        registry._unregister_class(registry_key)

        # Re-register — default resumes
        registry.register_schema(_HotGS)
        val, _ = registry.resolve("hot.gs.alpha")
        assert val == 7  # back to schema default
