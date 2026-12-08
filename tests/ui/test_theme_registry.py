# tests/ui/test_theme_registry.py
"""Tests for ThemeRegistry typed accessors and registration."""

from __future__ import annotations

import pytest

from haybale_testing.themes.node import TestNodeTheme
from haybale_testing.themes.workbench import TestDarkTheme, TestLightTheme
from haywire.ui.themes.decorator import theme
from haywire.ui.themes.registry import ThemeRegistry
from haywire.ui.themes.workbench import BaseTheme

# ---------------------------------------------------------------------------
# Helpers — fresh registry per test
# ---------------------------------------------------------------------------


def _make_registry() -> ThemeRegistry:
    r = ThemeRegistry()
    r.register_workbench(TestDarkTheme)
    r.register_workbench(TestLightTheme)
    r.register_node_theme(TestNodeTheme)
    return r


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------


class TestThemeRegistration:
    def test_class_filter_rejects_undecorated(self):
        class _Bare(BaseTheme):
            bg_page = "#000"

        r = ThemeRegistry()
        assert r._class_filter(_Bare) is False


# ---------------------------------------------------------------------------
# Typed accessors
# ---------------------------------------------------------------------------


class TestThemeAccessors:
    def test_get_workbench_unknown_raises(self):
        r = _make_registry()
        with pytest.raises(KeyError):
            r.get_workbench("nonexistent")

    def test_get_workbench_rejects_a_node_theme_key(self):
        """get_workbench must not hand back a node-flavoured theme."""
        r = _make_registry()
        with pytest.raises(KeyError):
            r.get_workbench(TestNodeTheme.class_identity.registry_key)


# ---------------------------------------------------------------------------
# Custom theme registration
# ---------------------------------------------------------------------------


@theme(theme_type="workbench", registry_id="custom-test", label="Custom Test")
class _CustomTheme(BaseTheme):
    bg_page = "#abcdef"
    accent = "#123456"


class TestCustomThemeRegistration:
    def test_list_includes_custom(self):
        r = ThemeRegistry()
        r.register_workbench(_CustomTheme)
        assert _CustomTheme.class_identity.registry_key in r.list_workbench_keys()
